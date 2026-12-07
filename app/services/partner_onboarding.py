"""Partner KYC verification queue, approve/reject transitions, and offline admin onboarding."""

from datetime import time as dt_time
import re
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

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
from app.model.operations import VerificationDocument
from app.services import audit, auth
from app.services.phone import normalize_phone

DRIVER_REQUIRED_DOCS = {"CCCD_FRONT", "CCCD_BACK", "DRIVER_LICENSE"}
RESTAURANT_REQUIRED_DOCS = {"BUSINESS_LICENSE", "FOOD_SAFETY_CERT", "STORE_PHOTO"}


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return f"{cleaned or 'quan'}-{uuid4().hex[:6]}"


def doc_data(doc: VerificationDocument) -> dict:
    preview_url = (
        doc.file_path
        if doc.file_path.startswith("/static/")
        else f"/api/v1/admin/verifications/documents/{doc.doc_id}"
    )
    return {
        "doc_id": doc.doc_id,
        "user_id": doc.user_id,
        "doc_type": doc.doc_type,
        "file_path": doc.file_path,
        "preview_url": preview_url,
        "mime_type": doc.mime_type,
        "size_bytes": doc.size_bytes,
        "digest": doc.digest,
        "review_status": doc.review_status,
        "reject_reason": doc.reject_reason,
        "reviewed_by": doc.reviewed_by,
        "reviewed_at": doc.reviewed_at.isoformat() if doc.reviewed_at else None,
        "created_at": doc.created_at.isoformat(),
    }


def missing_required_docs(role: UserRole, doc_types: set[str]) -> list[str]:
    normalized = set(doc_types)
    if "CCCD" in normalized:
        normalized.update({"CCCD_FRONT", "CCCD_BACK"})
    if role == UserRole.DRIVER:
        return sorted(DRIVER_REQUIRED_DOCS - normalized)
    if role == UserRole.RESTAURANT_MANAGER:
        return sorted(RESTAURANT_REQUIRED_DOCS - normalized)
    return []


def partner_detail(db: Session, user: User) -> dict:
    docs = list(
        db.scalars(
            select(VerificationDocument)
            .where(VerificationDocument.user_id == user.id)
            .order_by(VerificationDocument.doc_id.desc())
        )
    )
    profile: dict = {}
    if user.role == UserRole.DRIVER:
        drv = db.scalar(select(Driver).where(Driver.user_id == user.id))
        if drv:
            profile = {
                "driver_id": drv.id,
                "vehicle_type": drv.vehicle_type.value,
                "license_plate": drv.license_plate,
            }
    elif user.role == UserRole.RESTAURANT_MANAGER:
        rest = db.scalar(select(Restaurant).where(Restaurant.owner_id == user.id))
        if rest:
            profile = {
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "address": rest.address,
                "phone": rest.phone,
                "opening_time": rest.opening_time.strftime("%H:%M") if rest.opening_time else None,
                "closing_time": rest.closing_time.strftime("%H:%M") if rest.closing_time else None,
            }
    return {
        "user_id": user.id,
        "full_name": user.full_name,
        "phone": user.phone,
        "email": user.email,
        "role": user.role.value,
        "status": user.status.value,
        "is_verified": user.is_verified,
        "reject_reason": user.reject_reason,
        "created_by_admin_id": user.created_by_admin_id,
        "created_at": user.created_at.isoformat(),
        "profile": profile,
        "documents": [doc_data(d) for d in docs],
    }


def list_verifications(
    db: Session, *, role: str | None = None, status: str | None = "PENDING_APPROVAL"
) -> list[dict]:
    stmt = select(User).where(
        User.role.in_([UserRole.DRIVER, UserRole.RESTAURANT_MANAGER])
    )
    if role:
        key = role.strip().upper()
        if key in ("RESTAURANT", "MERCHANT", "RESTAURANT_MANAGER"):
            stmt = stmt.where(User.role == UserRole.RESTAURANT_MANAGER)
        elif key == "DRIVER":
            stmt = stmt.where(User.role == UserRole.DRIVER)
        else:
            raise HTTPException(422, "role phải là DRIVER hoặc RESTAURANT.")
    if status:
        try:
            st = UserStatus(status.strip().upper())
        except ValueError as exc:
            raise HTTPException(422, "status không hợp lệ.") from exc
        stmt = stmt.where(User.status == st)
    users = list(db.scalars(stmt.order_by(User.created_at.desc())))
    return [partner_detail(db, u) for u in users]


def approve_partner(db: Session, admin: User, user_id: int, note: str | None = None) -> dict:
    user = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not user or user.role not in (UserRole.DRIVER, UserRole.RESTAURANT_MANAGER):
        raise HTTPException(404, "Không tìm thấy hồ sơ đối tác.")

    docs = list(
        db.scalars(
            select(VerificationDocument)
            .where(VerificationDocument.user_id == user.id)
            .with_for_update()
        )
    )
    if user.created_by_admin_id is None:
        if user.phone_verified_at is None:
            raise HTTPException(409, "Đối tác chưa xác thực OTP số điện thoại.")
        existing_types = {d.doc_type for d in docs if d.review_status != "REJECTED"}
        missing = missing_required_docs(user.role, existing_types)
        if missing:
            raise HTTPException(
                422, "Hồ sơ còn thiếu giấy tờ KYC bắt buộc: " + ", ".join(missing)
            )

    before = {"status": user.status.value}
    now = utcnow()
    user.status = UserStatus.ACTIVE
    user.is_verified = True
    user.reject_reason = None

    if user.role == UserRole.RESTAURANT_MANAGER:
        rest = db.scalar(
            select(Restaurant).where(Restaurant.owner_id == user.id).with_for_update()
        )
        if rest is None:
            raise HTTPException(409, "Chủ quán chưa có hồ sơ nhà hàng.")
        rest.is_active = True
    elif user.role == UserRole.DRIVER:
        drv = db.scalar(
            select(Driver).where(Driver.user_id == user.id).with_for_update()
        )
        if drv is None:
            raise HTTPException(409, "Tài xế chưa có hồ sơ phương tiện.")

    for d in docs:
        d.review_status = "APPROVED"
        d.reject_reason = None
        d.reviewed_by = admin.id
        d.reviewed_at = now

    audit.record(
        db,
        admin.id,
        "PARTNER_KYC_APPROVED",
        "user",
        user.id,
        before=before,
        after={"status": user.status.value, "docs_approved": len(docs)},
        reason=note or "Admin approved partner KYC documents",
    )
    db.commit()
    return partner_detail(db, user)


def reject_partner(
    db: Session, admin: User, user_id: int, reject_reason: str
) -> dict:
    clean_reason = reject_reason.strip()
    if len(clean_reason) < 3:
        raise HTTPException(422, "Vui lòng nhập lý do từ chối tối thiểu 3 ký tự.")

    user = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not user or user.role not in (UserRole.DRIVER, UserRole.RESTAURANT_MANAGER):
        raise HTTPException(404, "Không tìm thấy hồ sơ đối tác.")

    before = {"status": user.status.value}
    now = utcnow()
    user.status = UserStatus.REJECTED
    user.reject_reason = clean_reason

    if user.role == UserRole.RESTAURANT_MANAGER:
        rest = db.scalar(
            select(Restaurant).where(Restaurant.owner_id == user.id).with_for_update()
        )
        if rest:
            rest.is_active = False
            rest.is_open = False
    elif user.role == UserRole.DRIVER:
        drv = db.scalar(
            select(Driver).where(Driver.user_id == user.id).with_for_update()
        )
        if drv:
            drv.is_online = False

    docs = list(
        db.scalars(
            select(VerificationDocument)
            .where(
                VerificationDocument.user_id == user.id,
                VerificationDocument.review_status == "PENDING",
            )
            .with_for_update()
        )
    )
    for d in docs:
        d.review_status = "REJECTED"
        d.reject_reason = clean_reason
        d.reviewed_by = admin.id
        d.reviewed_at = now

    audit.record(
        db,
        admin.id,
        "PARTNER_KYC_REJECTED",
        "user",
        user.id,
        before=before,
        after={"status": user.status.value},
        reason=clean_reason,
    )
    db.commit()
    return partner_detail(db, user)


def create_offline_partner(
    db: Session,
    admin: User,
    *,
    role: str,
    full_name: str,
    phone_number: str,
    password: str,
    email: str | None = None,
    vehicle_type: str = "MOTORBIKE",
    license_plate: str | None = None,
    restaurant_name: str | None = None,
    restaurant_address: str | None = None,
    opening_time: dt_time = dt_time(7, 0),
    closing_time: dt_time = dt_time(21, 30),
    latitude: float = 10.778921,
    longitude: float = 106.691405,
    uploaded_docs: list[tuple[str, str, str, int] | tuple[str, str, str, int, str]] | None = None,
) -> dict:
    norm_role = role.strip().upper()
    if norm_role in ("RESTAURANT", "MERCHANT", "RESTAURANT_MANAGER"):
        target_role = UserRole.RESTAURANT_MANAGER
    elif norm_role == "DRIVER":
        target_role = UserRole.DRIVER
    else:
        raise HTTPException(422, "Vai trò tạo trực tiếp phải là DRIVER hoặc RESTAURANT.")

    try:
        clean_phone = normalize_phone(phone_number)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    clean_email = email.strip().lower() if email and email.strip() else None

    if db.scalar(select(User.id).where(User.phone == clean_phone)) is not None:
        raise HTTPException(409, "Số điện thoại đã được đăng ký.")
    if (
        clean_email
        and db.scalar(select(User.id).where(User.email == clean_email)) is not None
    ):
        raise HTTPException(409, "Email đã được đăng ký.")

    user = User(
        full_name=full_name.strip(),
        email=clean_email,
        phone=clean_phone,
        password_hash=auth.hash_password(password),
        role=target_role,
        status=UserStatus.ACTIVE,
        is_verified=True,
        created_by_admin_id=admin.id,
    )
    db.add(user)
    try:
        db.flush()
        db.add(
            Wallet(
                user_id=user.id,
                owner_type=(
                    WalletOwner.DRIVER
                    if target_role == UserRole.DRIVER
                    else WalletOwner.RESTAURANT
                ),
                balance=0,
                locked_balance=0,
                min_required_balance=100000 if target_role == UserRole.DRIVER else 0,
            )
        )
        if target_role == UserRole.DRIVER:
            db.add(
                Driver(
                    user_id=user.id,
                    license_plate=(license_plate or f"59X1-{user.id:04d}").strip(),
                    vehicle_type=VehicleType(vehicle_type),
                    is_online=False,
                    is_busy=False,
                )
            )
        else:
            r_name = (restaurant_name or f"Quán của {user.full_name}").strip()
            rest = Restaurant(
                owner_id=user.id,
                name=r_name,
                slug=_slugify(r_name),
                phone=clean_phone,
                address=(restaurant_address or "TP. Hồ Chí Minh").strip(),
                latitude=latitude,
                longitude=longitude,
                opening_time=opening_time,
                closing_time=closing_time,
                is_active=True,
                is_open=True,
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

        now = utcnow()
        for doc_item in uploaded_docs or []:
            doc_type, stored_name, mime_type, size_bytes = doc_item[:4]
            doc_digest = doc_item[4] if len(doc_item) > 4 else None
            db.add(
                VerificationDocument(
                    user_id=user.id,
                    doc_type=doc_type,
                    file_path=stored_name,
                    mime_type=mime_type,
                    size_bytes=size_bytes,
                    digest=doc_digest,
                    review_status="APPROVED",
                    reviewed_by=admin.id,
                    reviewed_at=now,
                )
            )

        audit.record(
            db,
            admin.id,
            "PARTNER_OFFLINE_CREATED",
            "user",
            user.id,
            after={
                "phone": clean_phone,
                "role": target_role.value,
                "status": UserStatus.ACTIVE.value,
                "created_by_admin_id": admin.id,
            },
            reason="Admin onboarded partner offline at headquarters",
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Số điện thoại hoặc email đã tồn tại.") from exc
    return partner_detail(db, user)
