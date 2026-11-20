"""Authentication & Common Upload APIs (STT 17–21 in Danh sách các API).

- STT 17: POST /api/v1/auth/register
- STT 18: POST /api/v1/auth/login
- STT 19: POST /api/v1/auth/logout
- STT 20: POST /api/v1/auth/refresh
- STT 21: POST /api/v1/common/upload (+ GET /api/v1/common/uploads/{filename})
"""
from datetime import timedelta, timezone
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import ValidationError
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
from app.model.operations import LoginAttempt, SystemConfig, UploadedFile
from app.schemas.auth import LoginPayload, LogoutPayload, RefreshTokenPayload, RegisterPayload
from app.services import audit, auth, proofs

router = APIRouter(tags=["Auth & Common"])
AUTH_PREFIX = "/api/v1/auth"
COMMON_PREFIX = "/api/v1/common"

ROLE_MAP = {
    "customer": UserRole.CUSTOMER,
    "merchant": UserRole.RESTAURANT_MANAGER,
    "restaurant_manager": UserRole.RESTAURANT_MANAGER,
    "driver": UserRole.DRIVER,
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
        "avatar_url": user.avatar_url,
    }


@router.post(AUTH_PREFIX + "/register", status_code=201)
def register(payload: RegisterPayload, db: Session = Depends(get_db)):
    role = ROLE_MAP.get(payload.role.lower())
    if role is None:
        raise HTTPException(422, "Vai trò đăng ký phải là customer, merchant hoặc driver.")
    existing = db.scalar(
        select(User.id).where(or_(func.lower(User.email) == payload.email.lower(), User.phone == payload.phone))
    )
    if existing is not None:
        raise HTTPException(409, "Email hoặc số điện thoại đã được đăng ký.")

    user = User(
        full_name=payload.full_name,
        email=payload.email.lower(),
        phone=payload.phone,
        password_hash=auth.hash_password(payload.password),
        role=role,
        status=UserStatus.ACTIVE,
        is_verified=True,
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
                is_active=True,
                is_open=True,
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

    tokens = auth.issue_token_pair(user.id)
    return {"user": _auth_user_data(user), **tokens}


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


@router.post(AUTH_PREFIX + "/login")
async def login(request: Request, response: Response, db: Session = Depends(get_db)):
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    try:
        if content_type == "application/json":
            body = await request.json()
            if isinstance(body, dict) and "username" not in body and ("email" in body or "phone" in body):
                body = {**body, "username": body.get("email") or body.get("phone")}
            payload = LoginPayload.model_validate(body)
        elif content_type in ("application/x-www-form-urlencoded", "multipart/form-data"):
            async with request.form() as form:
                username = form.get("username") or form.get("email") or form.get("phone")
                password = form.get("password")
                payload = LoginPayload(
                    username=username if isinstance(username, str) else "",
                    password=password if isinstance(password, str) else "",
                )
        else:
            raise HTTPException(415, "Hỗ trợ application/json hoặc application/x-www-form-urlencoded.")
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc
    except ValueError as exc:
        raise HTTPException(422, "Dữ liệu đăng nhập không hợp lệ.") from exc

    identifier = payload.username.strip()
    lock_key = identifier.lower()[:160]
    now = utcnow()
    max_attempts, lock_minutes = _get_auth_lockout_cfg(db)

    attempt = db.get(LoginAttempt, lock_key)
    if attempt and attempt.locked_until:
        locked_until = attempt.locked_until if attempt.locked_until.tzinfo else attempt.locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            remain_min = max(1, int((locked_until - now).total_seconds() // 60) + 1)
            raise HTTPException(
                429,
                f"Tài khoản tạm khóa đăng nhập do nhập sai quá {max_attempts} lần. Vui lòng thử lại sau {remain_min} phút.",
            )

    user = db.scalar(
        select(User).where(
            or_(
                func.lower(User.email) == identifier.lower(),
                User.phone == identifier,
                func.lower(User.full_name) == identifier.lower(),
            )
        )
    )
    if user is None or not auth.verify_password(payload.password, user.password_hash):
        if attempt is None:
            attempt = LoginAttempt(identifier=lock_key, failed_count=1, updated_at=now)
            db.add(attempt)
        else:
            prev_locked = attempt.locked_until if (attempt.locked_until is None or attempt.locked_until.tzinfo) else attempt.locked_until.replace(tzinfo=timezone.utc)
            if prev_locked is not None and prev_locked <= now:
                attempt.failed_count = 1
                attempt.locked_until = None
            else:
                attempt.failed_count += 1
            attempt.updated_at = now
        if attempt.failed_count >= max_attempts:
            attempt.locked_until = now + timedelta(minutes=lock_minutes)
            db.commit()
            raise HTTPException(
                429,
                f"Nhập sai quá {max_attempts} lần liên tiếp. Tài khoản tạm khóa {lock_minutes} phút.",
            )
        db.commit()
        raise HTTPException(401, "Tài khoản hoặc mật khẩu không chính xác.", headers={"WWW-Authenticate": "Bearer"})
    if user.status != UserStatus.ACTIVE:
        raise HTTPException(403, "Tài khoản đang chờ duyệt hoặc đã bị khóa.")

    if attempt is not None:
        db.delete(attempt)
        db.commit()

    tokens = auth.issue_token_pair(user.id)
    response.set_cookie(
        key="access_token",
        value=tokens["access_token"],
        httponly=True,
        samesite="lax",
        max_age=tokens["expires_in"],
    )
    return {"user": _auth_user_data(user), **tokens}


@router.post(AUTH_PREFIX + "/logout")
def logout(
    response: Response,
    payload: LogoutPayload | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(auth.bearer),
    db: Session = Depends(get_db),
):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(401, "Cần Bearer token để đăng xuất.", headers={"WWW-Authenticate": "Bearer"})
    decoded = auth.revoke_token(db, credentials.credentials, allowed_purposes={"customer-api-v1"})
    if payload and payload.refresh_token:
        try:
            auth.revoke_token(db, payload.refresh_token, allowed_purposes={"refresh-token-v1"})
        except HTTPException:
            pass
    response.delete_cookie("access_token")
    return {"ok": True, "user_id": decoded["sub"], "message": "Đã đăng xuất thành công."}


@router.post(AUTH_PREFIX + "/refresh")
def refresh_token(
    payload: RefreshTokenPayload | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(auth.bearer),
    db: Session = Depends(get_db),
):
    raw_token = payload.refresh_token if payload else (credentials.credentials if credentials else None)
    if not raw_token:
        raise HTTPException(422, "Cần cung cấp refresh_token.")
    decoded = auth.decode_signed_token(raw_token, allowed_purposes={"refresh-token-v1"})
    if auth.is_token_revoked(db, decoded["_jti"]):
        raise HTTPException(401, "Refresh token đã bị thu hồi.", headers={"WWW-Authenticate": "Bearer"})
    user = auth.require_role(db, decoded["sub"])
    auth.revoke_token(db, raw_token, allowed_purposes={"refresh-token-v1"})
    tokens = auth.issue_token_pair(user.id)
    return {"user": _auth_user_data(user), **tokens}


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
                                "enum": ["dish", "restaurant", "document", "avatar", "general"],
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
            raise HTTPException(422, "category phải thuộc: dish, restaurant, document, avatar, general.")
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
def get_uploaded_file(filename: str):
    path = proofs.upload_path(filename)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})
