"""Admin endpoints 40–48, plus live Dispatch Map WebSocket."""

import asyncio
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
import re
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.model.database import SessionLocal, get_db
from app.model.entities import (
    Driver,
    Order,
    Restaurant,
    User,
    UserRole,
    UserStatus,
    WalletOwner,
    WalletTxType,
    utcnow,
)
from app.model.operations import AuditLog, DriverOffer, VerificationDocument
from app.schemas.auth import KycApprovePayload, KycRejectPayload
from app.schemas.customer import Payload
from app.schemas.operations import (
    CancelOrderPayload,
    FeeSettingsPayload,
    PositiveMoney,
    UserStatusPayload,
    VoucherCreatePayload,
    VoucherUpdatePayload,
    AssignDriverPayload,
    RedispatchPayload,
    UserRolePayload,
)
from app.services import (
    admin as service,
    audit,
    driver as driver_service,
    finance,
    gps_hub,
    kyc_uploads,
    partner_onboarding,
)
from app.services.auth import current_admin, require_role, token_user_id, verify_ws_user
from app.services.customer import TERMINAL, customer_status, distance_km, number
from app.services.driver import GPS_MAX_AGE_SECONDS
from app.services.fees import fees_data, get_fees

router = APIRouter(
    prefix="/api/v1/admin", tags=["Admin"], dependencies=[Depends(current_admin)]
)
ws_router = APIRouter(tags=["Admin"])


@router.patch("/users/{user_id}/role")
def change_user_role(
    user_id: int,
    payload: UserRolePayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    from app.services.interventions import AdminInterventionService

    return AdminInterventionService.change_role(db, actor, user_id, payload)


@router.get("/orders/{order_id:int}")
def order_detail(order_id: int, db: Session = Depends(get_db)):
    from app.services.customer import order_data

    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(404, "Không tìm thấy đơn.")
    return {**order_data(order, detail=True), "driver_id": order.driver_id}


@router.get("/orders/{order_id}/eligible-drivers")
def eligible_drivers(order_id: int, db: Session = Depends(get_db)):
    from app.services.interventions import AdminInterventionService

    return AdminInterventionService.eligible(db, order_id)


@router.post("/orders/{order_id}/assign-driver")
def assign_driver(
    order_id: int,
    payload: AssignDriverPayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    from app.services.interventions import AdminInterventionService

    return AdminInterventionService.assign(db, actor, order_id, payload)


@router.post("/orders/{order_id}/redispatch")
def redispatch(
    order_id: int,
    payload: RedispatchPayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    from app.services.interventions import AdminInterventionService

    return AdminInterventionService.redispatch(db, actor, order_id, payload)


@router.get("/users")
def list_users(
    role: str | None = None,
    status: UserStatus | None = None,
    q: str | None = Query(None, max_length=150),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    conditions = []
    if role:
        mapped = service.ROLE_ALIASES.get(role.lower())
        if mapped is None:
            raise HTTPException(
                422, "Vai trò phải là customer, merchant, driver hoặc admin."
            )
        conditions.append(User.role == mapped)
    if status:
        conditions.append(User.status == status)
    if q:
        conditions.append(
            or_(
                func.lower(User.full_name).contains(q.lower(), autoescape=True),
                func.lower(User.email).contains(q.lower(), autoescape=True),
                User.phone.contains(q, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(User).where(*conditions))
    users = db.scalars(
        select(User)
        .where(*conditions)
        .order_by(User.created_at.desc(), User.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "items": [service.user_data(u) for u in users],
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    }


@router.patch("/users/{user_id}/status")
def update_user_status(
    user_id: int,
    payload: UserStatusPayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    return service.update_user_status(db, actor, user_id, payload)


@router.get("/orders/incidents")
def incidents(
    kind: (
        Literal["CANCELLED", "UNASSIGNED", "DELAYED", "NO_DRIVER_ACCEPTED"] | None
    ) = None,
    delay_minutes: int = Query(60, ge=1, le=1440),
    unassigned_minutes: int = Query(10, ge=1, le=1440),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    predicates = service.incident_predicates(delay_minutes, unassigned_minutes)
    condition = predicates[kind] if kind else or_(*predicates.values())
    total = db.scalar(select(func.count()).select_from(Order).where(condition))
    rows = db.execute(
        select(
            Order, *[predicate.label(label) for label, predicate in predicates.items()]
        )
        .where(condition)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [
            {
                "order_id": row[0].id,
                "order_code": row[0].order_code,
                "status": customer_status(row[0].status),
                "internal_status": row[0].status.value,
                "driver_id": row[0].driver_id,
                "restaurant_id": row[0].restaurant_id,
                "created_at": row[0].created_at.isoformat(),
                "cancel_reason": row[0].reject_or_cancel_reason,
                "reasons": [label for label in predicates if row._mapping[label]],
            }
            for row in rows
        ],
        "thresholds": {
            "delay_minutes": delay_minutes,
            "unassigned_minutes": unassigned_minutes,
        },
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    }


@router.post("/orders/auto-expire-pending")
def auto_expire_pending(
    timeout_seconds: int | None = Query(None, ge=1, le=86400),
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    return service.auto_expire_pending_orders(
        db, actor, timeout_seconds=timeout_seconds
    )


@router.post("/orders/{order_id}/cancel")
def cancel_order(
    order_id: int,
    payload: CancelOrderPayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    return service.cancel_order(db, actor, order_id, payload.reason)


@router.get("/vouchers")
def list_admin_vouchers(db: Session = Depends(get_db)):
    return service.list_vouchers(db)


@router.post("/vouchers", status_code=201)
def create_admin_voucher(
    payload: VoucherCreatePayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    return service.create_voucher(db, actor, payload)


@router.patch("/vouchers/{code}")
def update_admin_voucher(
    code: str,
    payload: VoucherUpdatePayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    return service.update_voucher(db, actor, code, payload)


@router.get("/audit-logs")
def audit_logs(
    actor_id: int | None = Query(None, gt=0),
    action: str | None = Query(None, max_length=60),
    entity_type: str | None = Query(None, max_length=40),
    entity_id: str | None = Query(None, max_length=64),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    conditions = []
    for field, value in (
        (AuditLog.actor_id, actor_id),
        (AuditLog.action, action),
        (AuditLog.entity_type, entity_type),
        (AuditLog.entity_id, entity_id),
    ):
        if value is not None:
            conditions.append(field == value)
    total = db.scalar(select(func.count()).select_from(AuditLog).where(*conditions))
    logs = db.scalars(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "items": [
            {
                "id": log.id,
                "actor_id": log.actor_id,
                "action": log.action,
                "entity_type": log.entity_type,
                "entity_id": log.entity_id,
                "before": log.before,
                "after": log.after,
                "reason": log.reason,
                "created_at": log.created_at.isoformat(),
            }
            for log in logs
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    }


def _build_dispatch_map(db: Session, page: int = 1, page_size: int = 100) -> dict:
    online = [Driver.is_online.is_(True), User.status == UserStatus.ACTIVE]
    total = db.scalar(
        select(func.count())
        .select_from(Driver)
        .join(User, Driver.user_id == User.id)
        .where(*online)
    )
    if driver_service._is_postgres(db):
        rows = db.execute(
            select(Driver, func.ST_Y(Driver.geom), func.ST_X(Driver.geom))
            .join(User, Driver.user_id == User.id)
            .where(*online)
            .order_by(Driver.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    else:
        rows = db.execute(
            select(Driver, Driver.current_latitude, Driver.current_longitude)
            .join(User, Driver.user_id == User.id)
            .where(*online)
            .order_by(Driver.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    active_orders = list(
        db.scalars(
            select(Order).where(
                Order.status.not_in(TERMINAL), Order.driver_id.is_not(None)
            )
        )
    )
    active_by_driver = {o.driver_id: o.order_code for o in active_orders}
    hot = db.execute(
        select(
            Restaurant.id,
            Restaurant.name,
            Restaurant.latitude,
            Restaurant.longitude,
            func.count(Order.id),
            func.count(Order.id).filter(Order.driver_id.is_(None)),
        )
        .join(Order, Order.restaurant_id == Restaurant.id)
        .where(Order.status.not_in(TERMINAL))
        .group_by(Restaurant.id)
        .order_by(func.count(Order.id).desc(), Restaurant.id)
        .limit(501)
    ).all()
    offer_rows = db.execute(
        select(DriverOffer, Order, Driver)
        .join(Order, Order.id == DriverOffer.order_id)
        .join(Driver, Driver.id == DriverOffer.driver_id)
        .options(joinedload(Order.restaurant), joinedload(Driver.user))
        .order_by(DriverOffer.created_at.desc(), DriverOffer.id.desc())
        .limit(20)
    ).all()
    recent_offers = []
    for offer, ord_obj, drv in offer_rows:
        dist_km = (
            distance_km(
                drv.current_latitude,
                drv.current_longitude,
                ord_obj.restaurant.latitude,
                ord_obj.restaurant.longitude,
            )
            if drv.current_latitude is not None
            and drv.current_longitude is not None
            and ord_obj.restaurant
            else None
        )
        recent_offers.append(
            {
                "offer_id": offer.id,
                "order_id": ord_obj.id,
                "order_code": ord_obj.order_code,
                "driver_id": drv.id,
                "driver_name": drv.user.full_name if drv.user else None,
                "restaurant_name": (
                    ord_obj.restaurant.name if ord_obj.restaurant else None
                ),
                "distance_km": dist_km,
                "status": offer.status,
                "expires_at": (
                    offer.expires_at.isoformat() if offer.expires_at else None
                ),
                "created_at": (
                    offer.created_at.isoformat() if offer.created_at else None
                ),
            }
        )
    now = utcnow()
    return {
        "drivers": [
            {
                "id": d.id,
                "name": d.user.full_name,
                "is_busy": d.id in active_by_driver,
                "license_plate": d.license_plate,
                "vehicle_type": d.vehicle_type.value if d.vehicle_type else None,
                "active_order_code": active_by_driver.get(d.id),
                "latitude": number(lat),
                "longitude": number(lon),
                "location_updated_at": (
                    d.last_active_at.isoformat() if d.last_active_at else None
                ),
                "gps_is_fresh": bool(
                    d.last_active_at
                    and (
                        d.last_active_at.replace(tzinfo=timezone.utc)
                        if d.last_active_at.tzinfo is None
                        else d.last_active_at
                    )
                    >= now - timedelta(seconds=GPS_MAX_AGE_SECONDS)
                    and lat is not None
                    and lon is not None
                ),
            }
            for d, lat, lon in rows
        ],
        "hotspots": [
            {
                "restaurant_id": r[0],
                "name": r[1],
                "latitude": number(r[2]),
                "longitude": number(r[3]),
                "active_orders": r[4],
                "unassigned_orders": r[5],
            }
            for r in hot[:500]
        ],
        "recent_offers": recent_offers,
        "dispatch_config": driver_service.get_dispatch_config(db),
        "hotspots_truncated": len(hot) > 500,
        "page": page,
        "page_size": page_size,
        "total_drivers": total,
        "total_pages": (total + page_size - 1) // page_size,
    }


@router.get("/dispatch/map")
def dispatch_map(
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return _build_dispatch_map(db, page=page, page_size=page_size)


@router.get("/reports/overview")
def reports_overview(
    from_date: date | None = None,
    to_date: date | None = None,
    db: Session = Depends(get_db),
):
    today = datetime.now(service.ZONE).date()
    return service.overview(
        db, from_date or today - timedelta(days=29), to_date or today
    )


@router.get("/settings/fees")
def view_fees(db: Session = Depends(get_db)):
    return fees_data(get_fees(db))


@router.put("/settings/fees")
def update_fees(
    payload: FeeSettingsPayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    return service.update_fees(db, actor, payload)


@router.get("/verifications")
def list_partner_verifications(
    role: str | None = None,
    status: str | None = "PENDING_APPROVAL",
    db: Session = Depends(get_db),
):
    items = partner_onboarding.list_verifications(db, role=role, status=status)
    return {"items": items, "total": len(items)}


@router.post("/verifications/{user_id}/approve")
def approve_partner_kyc(
    user_id: int,
    payload: KycApprovePayload | None = None,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    return partner_onboarding.approve_partner(
        db, actor, user_id, payload.note if payload else None
    )


@router.post("/verifications/{user_id}/reject")
def reject_partner_kyc(
    user_id: int,
    payload: KycRejectPayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    return partner_onboarding.reject_partner(db, actor, user_id, payload.reject_reason)


@router.get("/verifications/documents/{doc_id}")
def get_verification_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.get(VerificationDocument, doc_id)
    if not doc:
        raise HTTPException(404, "Không tìm thấy tài liệu KYC.")
    sec_headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'",
    }
    if doc.file_path.startswith("/static/"):
        static_path = (
            Path(__file__).resolve().parents[1]
            / "public"
            / doc.file_path.lstrip("/")
        )
        if not static_path.is_file():
            raise HTTPException(404, "Không tìm thấy tệp mẫu.")
        return FileResponse(static_path, media_type=doc.mime_type, headers=sec_headers)
    path = kyc_uploads.kyc_file_path(doc.file_path)
    return FileResponse(path, media_type=doc.mime_type, headers=sec_headers)


@router.post("/partners/create-offline", status_code=201)
async def create_offline_partner_endpoint(
    request: Request,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "multipart/form-data":
        raise HTTPException(415, "Cần gửi multipart/form-data.")

    from app.services.phone import normalize_phone

    uploaded_docs: list[tuple[str, str, str, int, str]] = []
    async with request.form(max_files=6, max_fields=20) as form:
        role = str(form.get("role") or "").strip()
        full_name = str(form.get("full_name") or "").strip()
        raw_phone = str(form.get("phone_number") or "").strip()
        password = str(form.get("password") or "")
        email = str(form.get("email") or "").strip().lower() or None
        vehicle_type = str(form.get("vehicle_type") or "MOTORBIKE").strip().upper()
        license_plate = str(form.get("license_plate") or "").strip() or None
        restaurant_name = str(form.get("restaurant_name") or "").strip() or None
        restaurant_address = str(form.get("restaurant_address") or "").strip() or None
        open_raw = str(form.get("opening_time") or "07:00").strip()
        close_raw = str(form.get("closing_time") or "21:30").strip()
        lat_raw = str(form.get("latitude") or "").strip()
        lon_raw = str(form.get("longitude") or "").strip()

        if len(full_name) < 2:
            raise HTTPException(422, "Họ tên phải có ít nhất 2 ký tự.")
        if email is not None and (
            len(email) > 255 or not re.fullmatch(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email)
        ):
            raise HTTPException(422, "Email không hợp lệ.")
        if vehicle_type not in {"MOTORBIKE", "ELECTRIC_SCOOTER", "BICYCLE", "CAR"}:
            raise HTTPException(
                422,
                "vehicle_type phải thuộc: MOTORBIKE, ELECTRIC_SCOOTER, BICYCLE, CAR.",
            )
        try:
            latitude = float(lat_raw) if lat_raw else 10.778921
            longitude = float(lon_raw) if lon_raw else 106.691405
        except ValueError as exc:
            raise HTTPException(422, "Tọa độ latitude/longitude không hợp lệ.") from exc
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise HTTPException(422, "Tọa độ latitude/longitude nằm ngoài phạm vi hợp lệ.")
        try:
            phone_number = normalize_phone(raw_phone)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if len(password) < 8:
            raise HTTPException(422, "Mật khẩu phải có ít nhất 8 ký tự.")

        try:
            op_parts = [int(x) for x in open_raw.split(":")[:2]]
            cl_parts = [int(x) for x in close_raw.split(":")[:2]]
            opening_time = dt_time(op_parts[0], op_parts[1])
            closing_time = dt_time(cl_parts[0], cl_parts[1])
        except Exception as exc:
            raise HTTPException(422, "Giờ mở/đóng cửa không hợp lệ (HH:MM).") from exc

        doc_fields = (
            "CCCD_FRONT",
            "CCCD_BACK",
            "DRIVER_LICENSE",
            "BUSINESS_LICENSE",
            "FOOD_SAFETY_CERT",
            "STORE_PHOTO",
        )
        for doc_type in doc_fields:
            fobj = form.get(doc_type)
            if isinstance(fobj, StarletteUploadFile) and fobj.filename:
                raw_bytes = await fobj.read(kyc_uploads.MAX_KYC_BYTES + 1)
                if raw_bytes:
                    stored, mime, size, digest = await run_in_threadpool(
                        kyc_uploads.save_kyc_file,
                        raw_bytes,
                        fobj.filename,
                        fobj.content_type,
                    )
                    uploaded_docs.append((doc_type, stored, mime, size, digest))

    return partner_onboarding.create_offline_partner(
        db,
        actor,
        role=role,
        full_name=full_name,
        phone_number=phone_number,
        password=password,
        email=email,
        vehicle_type=vehicle_type,
        license_plate=license_plate,
        restaurant_name=restaurant_name,
        restaurant_address=restaurant_address,
        opening_time=opening_time,
        closing_time=closing_time,
        latitude=latitude,
        longitude=longitude,
        uploaded_docs=uploaded_docs,
    )


class AdminWalletDepositPayload(Payload):
    amount: PositiveMoney
    note: Annotated[str, Field(max_length=200)] | None = None


@router.post("/wallets/{user_id}/deposit")
def admin_deposit_partner_wallet(
    user_id: int,
    payload: AdminWalletDepositPayload,
    actor: User = Depends(current_admin),
    db: Session = Depends(get_db),
):
    target = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if target is None:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    owner_map = {
        UserRole.DRIVER: WalletOwner.DRIVER,
        UserRole.RESTAURANT_MANAGER: WalletOwner.RESTAURANT,
        UserRole.CUSTOMER: WalletOwner.CUSTOMER,
    }
    owner_type = owner_map.get(target.role)
    if owner_type is None:
        raise HTTPException(403, "Không thể nạp ví cho tài khoản quản trị.")
    wallet = finance.wallets_for(db, {target.id: owner_type})[target.id]
    before = number(wallet.balance)
    note = (payload.note or "").strip() or f"Admin nạp ký quỹ ví ({owner_type.value})"
    finance.post(db, wallet, None, WalletTxType.TOPUP, payload.amount, note)
    if (
        wallet.owner_type == WalletOwner.DRIVER
        and (wallet.balance - wallet.locked_balance) >= wallet.min_required_balance
    ):
        wallet.is_locked_for_dispatch = False
    audit.record(
        db,
        actor.id,
        "ADMIN_WALLET_DEPOSIT",
        "wallet",
        wallet.id,
        before={"balance": before, "target_user_id": target.id},
        after={"balance": number(wallet.balance), "deposit": number(payload.amount)},
        reason=note,
    )
    db.commit()
    db.refresh(wallet)
    return {
        "ok": True,
        "user_id": target.id,
        "owner_type": wallet.owner_type.value,
        "balance": number(wallet.balance),
        "locked_balance": number(wallet.locked_balance),
        "available_balance": round(number(wallet.balance) - number(wallet.locked_balance), 2),
        "is_locked_for_dispatch": bool(wallet.is_locked_for_dispatch),
    }


def _admin_map_snapshot(token: str) -> dict:
    with SessionLocal() as db:
        verify_ws_user(db, token, expected_role=UserRole.ADMIN)
        return _build_dispatch_map(db)


@ws_router.websocket("/ws/admin/dispatch-map")
async def admin_dispatch_map_socket(websocket: WebSocket):
    """First frame: {"token":"<bearer token>"}. Streams live GPS & dispatch updates to Admin."""
    await websocket.accept()
    reg_entry = None
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        if not isinstance(auth, dict) or not isinstance(auth.get("token"), str):
            await websocket.close(code=4401, reason="Cần gửi token ở frame đầu.")
            return
        snapshot = await run_in_threadpool(_admin_map_snapshot, auth["token"])
        reg_entry = gps_hub.register_admin(websocket)
        await websocket.send_json({"event": "MAP_SNAPSHOT", **snapshot})
        while True:
            text_msg = await websocket.receive_text()
            if text_msg.strip().upper() == "REFRESH":
                snap = await run_in_threadpool(_admin_map_snapshot, auth["token"])
                await websocket.send_json({"event": "MAP_SNAPSHOT", **snap})
    except HTTPException as exc:
        await websocket.close(
            code={401: 4401, 403: 4403, 404: 4404}.get(exc.status_code, 1011),
            reason=str(exc.detail),
        )
    except (asyncio.TimeoutError, ValueError, TypeError):
        await websocket.close(
            code=4401, reason="Frame xác thực không hợp lệ hoặc quá hạn."
        )
    except WebSocketDisconnect:
        pass
    finally:
        if reg_entry is not None:
            gps_hub.unregister_admin(reg_entry)
