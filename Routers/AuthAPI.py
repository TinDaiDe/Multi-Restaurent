"""Authentication & Common Upload APIs (STT 17–21 in Danh sách các API).

- STT 17: POST /api/v1/auth/register
- STT 18: POST /api/v1/auth/login
- STT 19: POST /api/v1/auth/logout
- STT 20: POST /api/v1/auth/refresh
- STT 21: POST /api/v1/common/upload (+ GET /api/v1/common/uploads/{filename})
"""

from datetime import timedelta, timezone
import os
import re
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import StringConstraints, ValidationError, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.model.database import get_db
from app.model.entities import (
    Driver,
    Menu,
    Restaurant,
    User,
    UserRole,
    UserStatus,
    VehicleType,
    Wallet,
    WalletOwner,
    utcnow,
)
from app.model.operations import (
    LoginAttempt,
    SystemConfig,
    UploadedFile,
    VerificationDocument,
)
from app.schemas.auth import (
    ChangePhonePayload,
    CustomerRegisterPayload,
    DriverRegisterPayload,
    ForgotPasswordResetPayload,
    KycApprovePayload,
    LoginPayload,
    LogoutPayload,
    PasswordStr,
    RefreshTokenPayload,
    RegisterPayload,
    RestaurantRegisterPayload,
    SendOtpPayload,
    VerifyOtpPayload,
)
from app.schemas.customer import Payload
from app.services import audit, auth, kyc_uploads, otp, partner_onboarding, proofs

router = APIRouter(tags=["Auth & Common"])
AUTH_PREFIX = "/api/v1/auth"
COMMON_PREFIX = "/api/v1/common"

ROLE_MAP = {
    "customer": UserRole.CUSTOMER,
    "merchant": UserRole.RESTAURANT_MANAGER,
    "restaurant": UserRole.RESTAURANT_MANAGER,
    "restaurant_manager": UserRole.RESTAURANT_MANAGER,
    "driver": UserRole.DRIVER,
}

VALID_KYC_DOC_TYPES = {
    "CCCD",
    "CCCD_FRONT",
    "CCCD_BACK",
    "DRIVER_LICENSE",
    "VEHICLE_REG",
    "BUSINESS_LICENSE",
    "FOOD_SAFETY_CERT",
    "STORE_PHOTO",
}

WALLET_OWNER_MAP = {
    UserRole.CUSTOMER: WalletOwner.CUSTOMER,
    UserRole.RESTAURANT_MANAGER: WalletOwner.RESTAURANT,
    UserRole.DRIVER: WalletOwner.DRIVER,
}

ALLOWED_UPLOAD_CATEGORIES = {"dish", "restaurant", "document", "avatar", "general"}


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return f"{cleaned or 'quan'}-{uuid4().hex[:6]}"


def _auth_user_data(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.full_name,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role.value,
        "status": user.status.value,
        "is_verified": user.is_verified,
        "phone_verified": bool(user.phone_verified_at),
        "reject_reason": user.reject_reason,
        "avatar_url": user.avatar_url,
    }


def _check_duplicate_user(db: Session, phone: str, email: str | None) -> None:
    filters = [User.phone == phone]
    if email:
        filters.append(func.lower(User.email) == email.lower())
    existing = db.scalar(select(User.id).where(or_(*filters)))
    if existing is not None:
        raise HTTPException(409, "Số điện thoại hoặc email đã được đăng ký.")


def _set_auth_cookie(response: Response, access_token: str, max_age: int) -> None:
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        samesite="lax",
        path="/",
        secure=(os.getenv("APP_ENV", "").strip().lower() == "production"),
        max_age=max_age,
    )


class ChangePasswordPayload(Payload):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_password: PasswordStr
    confirm_password: PasswordStr

    @model_validator(mode="after")
    def check_passwords(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Mật khẩu xác nhận không khớp.")
        return self


@router.post(AUTH_PREFIX + "/register", status_code=201)
def register(payload: RegisterPayload, db: Session = Depends(get_db)):
    if os.getenv("APP_ENV", "").strip().lower() == "production":
        raise HTTPException(
            410,
            "Endpoint đăng ký cũ đã ngưng hỗ trợ trên production. Vui lòng đăng ký theo vai trò kèm xác thực OTP.",
        )
    role = ROLE_MAP.get(payload.role.lower())
    if role is None:
        raise HTTPException(
            422, "Vai trò đăng ký phải là customer, restaurant hoặc driver."
        )
    _check_duplicate_user(db, payload.phone, payload.email)

    user = User(
        full_name=payload.full_name,
        email=payload.email.lower() if payload.email else None,
        phone=payload.phone,
        password_hash=auth.hash_password(payload.password),
        role=role,
        status=(
            UserStatus.ACTIVE
            if role == UserRole.CUSTOMER
            else UserStatus.PENDING_APPROVAL
        ),
        is_verified=role == UserRole.CUSTOMER,
    )
    db.add(user)
    try:
        db.flush()
        owner_type = WALLET_OWNER_MAP.get(role)
        if owner_type:
            db.add(
                Wallet(
                    user_id=user.id,
                    owner_type=owner_type,
                    balance=0,
                    locked_balance=0,
                    min_required_balance=100000 if role == UserRole.DRIVER else 0,
                )
            )
        if role == UserRole.RESTAURANT_MANAGER:
            rest_name = payload.restaurant_name or f"Quán của {user.full_name}"
            lat = payload.latitude if payload.latitude is not None else 10.778921
            lon = payload.longitude if payload.longitude is not None else 106.691405
            restaurant = Restaurant(
                owner_id=user.id,
                name=rest_name,
                slug=_slugify(rest_name),
                phone=user.phone,
                address=payload.restaurant_address or "TP. Hồ Chí Minh",
                latitude=lat,
                longitude=lon,
                is_active=False,
                is_open=False,
            )
            db.add(restaurant)
            db.flush()
            db.add(
                Menu(
                    restaurant_id=restaurant.id,
                    name="Thực đơn chính",
                    description="Danh mục món mặc định",
                    display_order=1,
                    is_active=True,
                )
            )
        elif role == UserRole.DRIVER:
            db.add(
                Driver(
                    user_id=user.id,
                    license_plate=payload.license_plate or f"59X1-{user.id:04d}",
                    vehicle_type=VehicleType(payload.vehicle_type),
                    is_online=False,
                    is_busy=False,
                )
            )
        audit.record(
            db,
            user.id,
            "USER_REGISTERED",
            "user",
            user.id,
            after={"email": user.email, "role": user.role.value},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Email hoặc số điện thoại đã được đăng ký.") from exc

    if user.status != UserStatus.ACTIVE:
        return {
            "user": _auth_user_data(user),
            "approval_required": True,
            "access_token": None,
            "refresh_token": None,
        }
    tokens = auth.issue_token_pair(
        user.id, session_version=user.session_version or 0
    )
    return {"user": _auth_user_data(user), "approval_required": False, **tokens}


def _get_auth_lockout_cfg(db: Session) -> tuple[int, int]:
    max_attempts = 5
    lock_minutes = 15
    try:
        cfg_attempts = db.get(SystemConfig, "MAX_LOGIN_ATTEMPTS")
        cfg_minutes = db.get(SystemConfig, "LOGIN_LOCKOUT_MINUTES")
        if cfg_attempts:
            max_attempts = max(1, int(float(cfg_attempts.value)))
        if cfg_minutes:
            lock_minutes = max(1, int(float(cfg_minutes.value)))
    except Exception:
        pass
    return max_attempts, lock_minutes


@router.post("/login")
@router.post(AUTH_PREFIX + "/login")
async def login(request: Request, response: Response, db: Session = Depends(get_db)):
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    try:
        if content_type == "application/json":
            body = await request.json()
            if (
                isinstance(body, dict)
                and "username" not in body
                and ("phone_number" in body or "email" in body or "phone" in body)
            ):
                body = {
                    **body,
                    "username": body.get("phone_number")
                    or body.get("phone")
                    or body.get("email"),
                }
            payload = LoginPayload.model_validate(body)
        elif content_type in (
            "application/x-www-form-urlencoded",
            "multipart/form-data",
        ):
            async with request.form() as form:
                username = (
                    form.get("username")
                    or form.get("phone_number")
                    or form.get("phone")
                    or form.get("email")
                )
                password = form.get("password")
                payload = LoginPayload(
                    username=username if isinstance(username, str) else "",
                    password=password if isinstance(password, str) else "",
                )
        else:
            raise HTTPException(
                415, "Hỗ trợ application/json hoặc application/x-www-form-urlencoded."
            )
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc
    except ValueError as exc:
        raise HTTPException(422, "Dữ liệu đăng nhập không hợp lệ.") from exc

    from app.services.login_guard import LoginGuard

    user = LoginGuard.authenticate(
        db, payload.username.strip(), payload.password, *_get_auth_lockout_cfg(db)
    )

    tokens = auth.issue_token_pair(
        user.id, session_version=user.session_version or 0
    )
    _set_auth_cookie(response, tokens["access_token"], tokens["expires_in"])
    return {"user": _auth_user_data(user), **tokens}


@router.post(AUTH_PREFIX + "/logout")
def logout(
    request: Request,
    response: Response,
    payload: LogoutPayload | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(auth.bearer),
    db: Session = Depends(get_db),
):
    raw_access = (
        credentials.credentials
        if credentials is not None and credentials.scheme.lower() == "bearer"
        else request.cookies.get("access_token")
    )
    if not raw_access:
        raise HTTPException(
            401,
            "Cần Bearer token để đăng xuất.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    decoded = auth.revoke_token(
        db, raw_access, allowed_purposes={"customer-api-v1"}
    )
    if not decoded:
        raise HTTPException(
            401,
            "Token đã đăng xuất hoặc bị thu hồi.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if payload and payload.refresh_token:
        try:
            auth.revoke_token(
                db, payload.refresh_token, allowed_purposes={"refresh-token-v1"}
            )
        except HTTPException:
            pass
    db.commit()
    response.delete_cookie("access_token", path="/")
    return {
        "ok": True,
        "user_id": decoded["sub"],
        "message": "Đã đăng xuất thành công.",
    }


@router.post(AUTH_PREFIX + "/refresh")
def refresh_token(
    payload: RefreshTokenPayload | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(auth.bearer),
    db: Session = Depends(get_db),
):
    raw_token = (
        payload.refresh_token
        if payload
        else (credentials.credentials if credentials else None)
    )
    if not raw_token:
        raise HTTPException(422, "Cần cung cấp refresh_token.")
    decoded = auth.decode_signed_token(raw_token, allowed_purposes={"refresh-token-v1"})
    if auth.is_token_revoked(db, decoded["_jti"]):
        raise HTTPException(
            401, "Refresh token đã bị thu hồi.", headers={"WWW-Authenticate": "Bearer"}
        )
    user = auth.require_role(db, decoded["sub"])
    if "sv" in decoded and decoded["sv"] != (user.session_version or 0):
        raise HTTPException(
            401,
            "Phiên đăng nhập đã hết hiệu lực. Vui lòng đăng nhập lại.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not auth.revoke_token(db, raw_token, allowed_purposes={"refresh-token-v1"}):
        raise HTTPException(
            401, "Refresh token đã bị thu hồi.", headers={"WWW-Authenticate": "Bearer"}
        )
    db.commit()
    if user.status != UserStatus.ACTIVE:
        return {
            "user": _auth_user_data(user),
            "approval_required": True,
            "access_token": None,
            "refresh_token": None,
        }
    tokens = auth.issue_token_pair(
        user.id, session_version=user.session_version or 0
    )
    return {"user": _auth_user_data(user), "approval_required": False, **tokens}


@router.post(
    COMMON_PREFIX + "/upload",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            "category": {
                                "type": "string",
                                "enum": [
                                    "dish",
                                    "restaurant",
                                    "document",
                                    "avatar",
                                    "general",
                                ],
                                "default": "general",
                            },
                        },
                    }
                }
            }
        }
    },
)
async def upload_file(
    request: Request,
    user: User = Depends(auth.current_user),
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "multipart/form-data":
        raise HTTPException(415, "Cần gửi multipart/form-data với trường file.")
    size = request.headers.get("content-length")
    if size and (not size.isdecimal() or int(size) > proofs.MAX_BYTES + 1024 * 1024):
        raise HTTPException(413, "Tệp tải lên vượt quá dung lượng cho phép.")

    async with request.form(max_files=1, max_fields=5) as form:
        file_obj = form.get("file")
        category = str(form.get("category") or "general").strip().lower()
        if category not in ALLOWED_UPLOAD_CATEGORIES:
            raise HTTPException(
                422, "category phải thuộc: dish, restaurant, document, avatar, general."
            )
        if not isinstance(file_obj, StarletteUploadFile):
            raise HTTPException(422, "Trường file phải là tệp hình ảnh.")
        raw_bytes = await file_obj.read(proofs.MAX_BYTES + 1)

    filename, byte_len = await run_in_threadpool(proofs.save_upload, raw_bytes)
    public_url = f"/api/v1/common/uploads/{filename}"
    record = UploadedFile(
        uploader_id=user.id,
        category=category,
        filename=filename,
        content_type="image/jpeg",
        size_bytes=byte_len,
        public_url=public_url,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return {
        "id": record.id,
        "filename": record.filename,
        "category": record.category,
        "content_type": record.content_type,
        "size_bytes": record.size_bytes,
        "url": record.public_url,
        "created_at": record.created_at.isoformat(),
    }


@router.get(COMMON_PREFIX + "/uploads/{filename}")
def get_uploaded_file(
    filename: str,
    request: Request,
    db: Session = Depends(get_db),
):
    record = db.scalar(select(UploadedFile).where(UploadedFile.filename == filename))
    is_doc = record is not None and record.category == "document"
    if is_doc:
        auth_header = request.headers.get("authorization", "")
        raw_token = (
            auth_header[7:].strip()
            if auth_header.lower().startswith("bearer ")
            else request.cookies.get("access_token")
        )
        if not raw_token:
            raise HTTPException(
                401, "Cần đăng nhập để xem tệp tài liệu.", headers={"WWW-Authenticate": "Bearer"}
            )
        decoded = auth.decode_signed_token(raw_token, allowed_purposes={"customer-api-v1"})
        if auth.is_token_revoked(db, decoded["_jti"]):
            raise HTTPException(
                401, "Token đã đăng xuất hoặc bị thu hồi.", headers={"WWW-Authenticate": "Bearer"}
            )
        actor = auth.require_role(db, decoded["sub"])
        if actor.role != UserRole.ADMIN and actor.id != record.uploader_id:
            raise HTTPException(403, "Không có quyền truy cập tài liệu này.")
    path = proofs.upload_path(filename)
    return FileResponse(
        path,
        media_type=record.content_type if record else "image/jpeg",
        headers={
            "Cache-Control": "private, no-store" if is_doc else "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _kyc_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(auth.bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            401,
            "Cần Bearer token phiên đăng ký/bổ sung hồ sơ.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return auth.require_scoped_user(
        db, credentials.credentials, {"kyc-upload-v1", "kyc-resubmit-v1"}
    )


@router.post(AUTH_PREFIX + "/send-otp")
def send_otp_endpoint(
    payload: SendOtpPayload, request: Request, db: Session = Depends(get_db)
):
    if payload.purpose == "RESET_PASSWORD":
        exists = db.scalar(select(User.id).where(User.phone == payload.phone_number))
        if exists is None:
            raise HTTPException(404, "Số điện thoại chưa được đăng ký tài khoản.")
    elif payload.purpose == "CHANGE_PHONE":
        exists = db.scalar(select(User.id).where(User.phone == payload.phone_number))
        if exists is not None:
            raise HTTPException(409, "Số điện thoại này đã được tài khoản khác sử dụng.")
    client_ip = request.client.host if request.client else "unknown"
    return otp.send_otp(
        db, payload.phone_number, payload.purpose, client_ip=client_ip
    )


@router.post(AUTH_PREFIX + "/verify-otp")
def verify_otp_endpoint(
    payload: VerifyOtpPayload, response: Response, db: Session = Depends(get_db)
):
    otp.verify_otp(db, payload.phone_number, payload.otp_code, payload.purpose)
    user = db.scalar(select(User).where(User.phone == payload.phone_number))

    if payload.purpose == "RESET_PASSWORD":
        if user is None:
            raise HTTPException(404, "Không tìm thấy tài khoản với số điện thoại này.")
        reset_token = auth.issue_scoped_token(
            user.id, "password-reset-v1", ttl_seconds=600
        )
        return {
            "verified": True,
            "purpose": "RESET_PASSWORD",
            "reset_token": reset_token,
            "expires_in_seconds": 600,
            "message": "Xác thực OTP thành công. Vui lòng nhập mật khẩu mới.",
        }

    if user is None:
        return {
            "verified": True,
            "purpose": "REGISTER",
            "message": "Xác thực số điện thoại thành công.",
        }

    user.is_verified = True
    user.phone_verified_at = utcnow()
    if user.role == UserRole.CUSTOMER:
        user.status = UserStatus.ACTIVE
        audit.record(
            db,
            user.id,
            "USER_OTP_ACTIVATED",
            "user",
            user.id,
            after={"status": user.status.value},
        )
        db.commit()
        tokens = auth.issue_token_pair(
            user.id, session_version=user.session_version or 0
        )
        _set_auth_cookie(response, tokens["access_token"], tokens["expires_in"])
        return {
            "verified": True,
            "purpose": "REGISTER",
            "next_step": "ACTIVE",
            "account_status": user.status.value,
            "user": _auth_user_data(user),
            **tokens,
        }

    audit.record(
        db,
        user.id,
        "PARTNER_PHONE_VERIFIED",
        "user",
        user.id,
        after={"status": user.status.value},
    )
    db.commit()
    onboarding_token = auth.issue_scoped_token(
        user.id, "kyc-upload-v1", ttl_seconds=3600
    )
    return {
        "verified": True,
        "purpose": "REGISTER",
        "next_step": "KYC_UPLOAD",
        "account_status": user.status.value,
        "onboarding_token": onboarding_token,
        "user": _auth_user_data(user),
    }


@router.post(AUTH_PREFIX + "/forgot-password/reset")
def forgot_password_reset(
    payload: ForgotPasswordResetPayload, db: Session = Depends(get_db)
):
    scoped = auth.require_scoped_user(
        db, payload.reset_token, allowed_purposes={"password-reset-v1"}
    )
    user = db.scalar(
        select(User)
        .where(User.id == scoped.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    if not auth.revoke_token(
        db, payload.reset_token, allowed_purposes={"password-reset-v1"}
    ):
        raise HTTPException(401, "Token đặt lại mật khẩu đã được sử dụng.")
    user.password_hash = auth.hash_password(payload.new_password)
    user.session_version = (user.session_version or 0) + 1
    audit.record(db, user.id, "PASSWORD_RESET", "user", user.id)
    db.commit()
    return {"ok": True, "message": "Đã đặt lại mật khẩu thành công. Bạn có thể đăng nhập ngay."}


@router.post(AUTH_PREFIX + "/change-password")
def change_password_endpoint(
    payload: ChangePasswordPayload,
    response: Response,
    user: User = Depends(auth.current_user),
    db: Session = Depends(get_db),
):
    auth.change_password(db, user, payload.current_password, payload.new_password)
    db.commit()
    tokens = auth.issue_token_pair(
        user.id, session_version=user.session_version or 0
    )
    _set_auth_cookie(response, tokens["access_token"], tokens["expires_in"])
    return {
        "ok": True,
        "message": "Đã đổi mật khẩu thành công. Các phiên đăng nhập cũ đã hết hiệu lực.",
        "user": _auth_user_data(user),
        **tokens,
    }


@router.post(AUTH_PREFIX + "/change-phone")
def change_phone_endpoint(
    payload: ChangePhonePayload,
    response: Response,
    user: User = Depends(auth.current_user),
    db: Session = Depends(get_db),
):
    if not auth.verify_password(payload.current_password, user.password_hash):
        raise HTTPException(401, "Mật khẩu hiện tại không chính xác.")
    if payload.new_phone_number == user.phone:
        raise HTTPException(422, "Số điện thoại mới phải khác số điện thoại hiện tại.")
    if (
        db.scalar(
            select(User.id).where(
                User.phone == payload.new_phone_number, User.id != user.id
            )
        )
        is not None
    ):
        raise HTTPException(409, "Số điện thoại này đã được tài khoản khác sử dụng.")

    otp.verify_otp(db, payload.new_phone_number, payload.otp_code, "CHANGE_PHONE")

    old_phone = user.phone
    user.phone = payload.new_phone_number
    user.phone_verified_at = utcnow()
    user.session_version = (user.session_version or 0) + 1

    if user.role == UserRole.RESTAURANT_MANAGER:
        rest = db.scalar(select(Restaurant).where(Restaurant.owner_id == user.id))
        if rest and rest.phone == old_phone:
            rest.phone = payload.new_phone_number

    audit.record(
        db,
        user.id,
        "USER_PHONE_CHANGED",
        "user",
        user.id,
        before={"phone": old_phone},
        after={"phone": user.phone, "session_version": user.session_version},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Số điện thoại đã được đăng ký.") from exc

    tokens = auth.issue_token_pair(
        user.id, session_version=user.session_version or 0
    )
    _set_auth_cookie(response, tokens["access_token"], tokens["expires_in"])
    return {
        "ok": True,
        "message": "Đã cập nhật số điện thoại mới. Các phiên đăng nhập cũ đã hết hiệu lực.",
        "user": _auth_user_data(user),
        **tokens,
    }


@router.post(AUTH_PREFIX + "/register/customer", status_code=201)
def register_customer(
    payload: CustomerRegisterPayload, db: Session = Depends(get_db)
):
    _check_duplicate_user(db, payload.phone_number, payload.email)
    user = User(
        full_name=payload.full_name,
        email=payload.email.lower() if payload.email else None,
        phone=payload.phone_number,
        password_hash=auth.hash_password(payload.password),
        role=UserRole.CUSTOMER,
        status=UserStatus.UNVERIFIED,
        is_verified=False,
    )
    db.add(user)
    try:
        db.flush()
        db.add(
            Wallet(
                user_id=user.id,
                owner_type=WalletOwner.CUSTOMER,
                balance=0,
                locked_balance=0,
                min_required_balance=0,
            )
        )
        audit.record(
            db,
            user.id,
            "CUSTOMER_REGISTERED_UNVERIFIED",
            "user",
            user.id,
            after={"phone": user.phone, "status": user.status.value},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Số điện thoại hoặc email đã được đăng ký.") from exc

    otp_info = otp.send_otp(db, user.phone, "REGISTER", skip_cooldown=True)
    return {
        "user": _auth_user_data(user),
        "next_step": "VERIFY_OTP",
        "otp": otp_info,
    }


@router.post(AUTH_PREFIX + "/register/driver", status_code=201)
def register_driver(payload: DriverRegisterPayload, db: Session = Depends(get_db)):
    _check_duplicate_user(db, payload.phone_number, payload.email)
    user = User(
        full_name=payload.full_name,
        email=payload.email.lower() if payload.email else None,
        phone=payload.phone_number,
        password_hash=auth.hash_password(payload.password),
        role=UserRole.DRIVER,
        status=UserStatus.UNVERIFIED,
        is_verified=False,
    )
    db.add(user)
    try:
        db.flush()
        db.add(
            Wallet(
                user_id=user.id,
                owner_type=WalletOwner.DRIVER,
                balance=0,
                locked_balance=0,
                min_required_balance=100000,
            )
        )
        db.add(
            Driver(
                user_id=user.id,
                license_plate=payload.license_plate,
                vehicle_type=VehicleType(payload.vehicle_type),
                is_online=False,
                is_busy=False,
            )
        )
        audit.record(
            db,
            user.id,
            "DRIVER_REGISTERED_UNVERIFIED",
            "user",
            user.id,
            after={"phone": user.phone, "license_plate": payload.license_plate},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Số điện thoại hoặc email đã được đăng ký.") from exc

    otp_info = otp.send_otp(db, user.phone, "REGISTER", skip_cooldown=True)
    return {
        "user": _auth_user_data(user),
        "next_step": "VERIFY_OTP",
        "otp": otp_info,
    }


@router.post(AUTH_PREFIX + "/register/restaurant", status_code=201)
def register_restaurant(
    payload: RestaurantRegisterPayload, db: Session = Depends(get_db)
):
    _check_duplicate_user(db, payload.phone_number, payload.email)
    user = User(
        full_name=payload.full_name,
        email=payload.email.lower() if payload.email else None,
        phone=payload.phone_number,
        password_hash=auth.hash_password(payload.password),
        role=UserRole.RESTAURANT_MANAGER,
        status=UserStatus.UNVERIFIED,
        is_verified=False,
    )
    db.add(user)
    try:
        db.flush()
        db.add(
            Wallet(
                user_id=user.id,
                owner_type=WalletOwner.RESTAURANT,
                balance=0,
                locked_balance=0,
                min_required_balance=0,
            )
        )
        lat = payload.latitude if payload.latitude is not None else 10.778921
        lon = payload.longitude if payload.longitude is not None else 106.691405
        rest = Restaurant(
            owner_id=user.id,
            name=payload.restaurant_name,
            slug=_slugify(payload.restaurant_name),
            phone=payload.phone_number,
            address=payload.restaurant_address,
            latitude=lat,
            longitude=lon,
            opening_time=payload.opening_time,
            closing_time=payload.closing_time,
            is_active=False,
            is_open=False,
        )
        db.add(rest)
        db.flush()
        db.add(
            Menu(
                restaurant_id=rest.id,
                name="Thực đơn chính",
                description="Danh mục món mặc định",
                display_order=1,
                is_active=True,
            )
        )
        audit.record(
            db,
            user.id,
            "RESTAURANT_REGISTERED_UNVERIFIED",
            "user",
            user.id,
            after={"phone": user.phone, "restaurant_name": rest.name},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Số điện thoại hoặc email đã được đăng ký.") from exc

    otp_info = otp.send_otp(db, user.phone, "REGISTER", skip_cooldown=True)
    return {
        "user": _auth_user_data(user),
        "next_step": "VERIFY_OTP",
        "otp": otp_info,
    }


@router.get(AUTH_PREFIX + "/kyc/documents")
def get_kyc_documents(
    user: User = Depends(_kyc_actor), db: Session = Depends(get_db)
):
    docs = list(
        db.scalars(
            select(VerificationDocument)
            .where(VerificationDocument.user_id == user.id)
            .order_by(VerificationDocument.doc_id.desc())
        )
    )
    doc_types = {d.doc_type for d in docs if d.review_status != "REJECTED"}
    return {
        "user": _auth_user_data(user),
        "documents": [partner_onboarding.doc_data(d) for d in docs],
        "missing_doc_types": partner_onboarding.missing_required_docs(
            user.role, doc_types
        ),
    }


@router.post(AUTH_PREFIX + "/kyc/upload", status_code=201)
async def upload_kyc_document(
    request: Request,
    user: User = Depends(_kyc_actor),
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "multipart/form-data":
        raise HTTPException(415, "Cần gửi multipart/form-data kèm tệp hồ sơ.")
    size = request.headers.get("content-length")
    if size and (not size.isdecimal() or int(size) > kyc_uploads.MAX_KYC_BYTES + 1024 * 1024):
        raise HTTPException(413, "Tệp hồ sơ tải lên vượt quá dung lượng cho phép.")

    async with request.form(max_files=1, max_fields=5) as form:
        file_obj = form.get("file")
        doc_type = str(form.get("doc_type") or "").strip().upper()
        if doc_type not in VALID_KYC_DOC_TYPES:
            raise HTTPException(422, "Loại giấy tờ KYC không hợp lệ.")
        if not isinstance(file_obj, StarletteUploadFile):
            raise HTTPException(422, "Vui lòng chọn tệp giấy tờ hợp lệ.")
        raw_bytes = await file_obj.read(kyc_uploads.MAX_KYC_BYTES + 1)
        orig_name = file_obj.filename
        orig_mime = file_obj.content_type

    stored_name, resolved_mime, byte_len, file_digest = await run_in_threadpool(
        kyc_uploads.save_kyc_file, raw_bytes, orig_name, orig_mime
    )

    # Replace any existing non-approved document of the same doc_type
    existing = list(
        db.scalars(
            select(VerificationDocument).where(
                VerificationDocument.user_id == user.id,
                VerificationDocument.doc_type == doc_type,
                VerificationDocument.review_status != "APPROVED",
            )
        )
    )
    old_paths = [
        old_doc.file_path
        for old_doc in existing
        if old_doc.file_path and not old_doc.file_path.startswith("/static/")
    ]
    for old_doc in existing:
        db.delete(old_doc)

    doc = VerificationDocument(
        user_id=user.id,
        doc_type=doc_type,
        file_path=stored_name,
        mime_type=resolved_mime,
        size_bytes=byte_len,
        digest=file_digest,
        review_status="PENDING",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    for old_name in old_paths:
        try:
            (kyc_uploads.kyc_dir() / old_name).unlink(missing_ok=True)
        except OSError:
            pass
    return partner_onboarding.doc_data(doc)


@router.post(AUTH_PREFIX + "/kyc/submit")
def submit_kyc_for_review(
    user: User = Depends(_kyc_actor), db: Session = Depends(get_db)
):
    if user.role not in (UserRole.DRIVER, UserRole.RESTAURANT_MANAGER):
        raise HTTPException(403, "Chỉ tài khoản đối tác mới cần gửi hồ sơ KYC.")
    if not user.is_verified:
        raise HTTPException(403, "Vui lòng xác thực OTP số điện thoại trước.")

    all_docs = list(
        db.scalars(
            select(VerificationDocument).where(
                VerificationDocument.user_id == user.id,
            )
        )
    )
    is_resubmit = user.status == UserStatus.REJECTED
    if is_resubmit:
        if not any(d.review_status == "PENDING" for d in all_docs):
            raise HTTPException(
                422,
                "Vui lòng tải lên ít nhất một giấy tờ bổ sung hoặc thay thế trước khi gửi lại.",
            )
        docs = all_docs
    else:
        docs = [d for d in all_docs if d.review_status != "REJECTED"]

    missing = partner_onboarding.missing_required_docs(
        user.role, {d.doc_type for d in docs}
    )
    if missing:
        raise HTTPException(
            422,
            "Vui lòng tải lên đầy đủ giấy tờ bắt buộc: " + ", ".join(missing),
        )

    if is_resubmit:
        for d in docs:
            if d.review_status == "REJECTED":
                d.review_status = "PENDING"
                d.reject_reason = None

    user.status = UserStatus.PENDING_APPROVAL
    user.reject_reason = None
    audit.record(
        db,
        user.id,
        "PARTNER_KYC_SUBMITTED",
        "user",
        user.id,
        after={"status": user.status.value, "doc_count": len(docs)},
    )
    db.commit()
    return {
        "ok": True,
        "account_status": user.status.value,
        "user": _auth_user_data(user),
        "message": "Đã gửi hồ sơ KYC. Tài khoản đang chờ quản trị viên xét duyệt.",
    }
