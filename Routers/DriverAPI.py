"""Driver endpoints 33–39, plus GPS telemetry, route history, live WebSocket & proof endpoints."""

import asyncio
from datetime import date, datetime

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.model.database import SessionLocal, get_db
from app.model.entities import Delivery, Driver, Order, User, UserRole, Wallet
from app.schemas.operations import (
    CompleteDeliveryPayload,
    DriverLocationPayload,
    DriverResponsePayload,
    DriverStatusPayload,
    DriverStepPayload,
)
from app.services import audit, driver as service, gps_hub, proofs
from app.services.admin import ZONE, date_window
from app.services.auth import current_driver, current_user, require_role, token_user_id
from app.services.customer import number

router = APIRouter(tags=["Driver"])
P = "/api/v1/driver"


@router.patch(P + "/status")
def set_status(
    payload: DriverStatusPayload,
    user: User = Depends(current_driver),
    db: Session = Depends(get_db),
):
    driver = service.profile(db, user.id, lock=True)
    before = {"is_online": driver.is_online}
    driver.is_online = payload.is_online
    db.flush()
    service.issue_offers(db, driver)
    audit.record(
        db,
        user.id,
        "DRIVER_STATUS_CHANGED",
        "driver",
        driver.id,
        before=before,
        after={"is_online": driver.is_online},
    )
    db.commit()
    drv_payload = service.driver_data(db, driver)
    gps_hub.broadcast_admin_sync(
        {"event": "DRIVER_STATUS_CHANGED", "driver": drv_payload}
    )
    return {
        "driver": drv_payload,
        "offers": service.offer_data(db, driver.id) if driver.is_online else [],
    }


@router.post(P + "/location")
def update_location(
    payload: DriverLocationPayload,
    user: User = Depends(current_driver),
    db: Session = Depends(get_db),
):
    return service.record_location(db, user, payload)


@router.get(P + "/dispatch-config")
def dispatch_config(
    user: User = Depends(current_driver), db: Session = Depends(get_db)
):
    return service.get_dispatch_config(db)


@router.get("/api/v1/orders/{order_id}/route-history", tags=["GPS Tracking"])
def order_route_history(
    order_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    order = db.get(Order, order_id)
    permitted = bool(
        order
        and (
            user.role == UserRole.ADMIN
            or (user.role == UserRole.CUSTOMER and order.customer_id == user.id)
            or (
                user.role == UserRole.DRIVER
                and order.driver
                and order.driver.user_id == user.id
            )
        )
    )
    if not permitted:
        raise HTTPException(404, "Không tìm thấy lộ trình đơn hàng.")
    return service.route_history_data(db, order)


def _driver_ws_bootstrap(token: str):
    user_id = token_user_id(token)
    with SessionLocal() as db:
        user = require_role(db, user_id, UserRole.DRIVER)
        driver = service.profile(db, user.id)
        order = service.active_order(db, driver.id)
        return {
            "driver_id": driver.id,
            "driver": service.driver_data(db, driver),
            "trip": service.trip_data(order) if order else None,
            "offers": (
                service.offer_data(db, driver.id)
                if driver.is_online and not order
                else []
            ),
            "config": service.get_dispatch_config(db),
        }


def _driver_ws_gps(token: str, raw_payload: dict):
    user_id = token_user_id(token)
    payload = DriverLocationPayload.model_validate(
        {
            "latitude": raw_payload.get("latitude"),
            "longitude": raw_payload.get("longitude"),
            "heading": raw_payload.get("heading"),
            "speed_kmh": raw_payload.get("speed_kmh"),
            "accuracy_m": raw_payload.get("accuracy_m"),
        }
    )
    with SessionLocal() as db:
        user = require_role(db, user_id, UserRole.DRIVER)
        return service.record_location(db, user, payload)


@router.websocket("/ws/driver/live")
async def driver_live_socket(websocket: WebSocket):
    """First frame: {"token":"<bearer token>"}. Receives NEW_OFFER pushes and accepts GPS_UPDATE frames."""
    await websocket.accept()
    reg_entry = None
    driver_id = None
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        if not isinstance(auth, dict) or not isinstance(auth.get("token"), str):
            await websocket.close(code=4401, reason="Cần gửi token ở frame đầu.")
            return
        token = auth["token"]
        snapshot = await run_in_threadpool(_driver_ws_bootstrap, token)
        driver_id = snapshot["driver_id"]
        reg_entry = gps_hub.register_driver(driver_id, websocket)
        await websocket.send_json({"event": "CONNECTED", **snapshot})
        while True:
            msg = await websocket.receive_json()
            if not isinstance(msg, dict):
                continue
            msg_type = str(msg.get("type", "")).upper()
            if msg_type == "PING":
                await websocket.send_json({"event": "PONG"})
            elif msg_type == "GPS_UPDATE":
                try:
                    res = await run_in_threadpool(_driver_ws_gps, token, msg)
                    await websocket.send_json({"event": "LOCATION_ACK", **res})
                except ValidationError as exc:
                    await websocket.send_json(
                        {
                            "event": "ERROR",
                            "detail": str(
                                exc.errors()[0].get("msg", "Tọa độ không hợp lệ")
                            ),
                        }
                    )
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
        if driver_id is not None and reg_entry is not None:
            gps_hub.unregister_driver(driver_id, reg_entry)


@router.post(P + "/orders/{order_id}/response")
def respond_to_offer(
    order_id: int,
    payload: DriverResponsePayload,
    user: User = Depends(current_driver),
    db: Session = Depends(get_db),
):
    return service.respond(db, user, order_id, payload.action)


# Static /current precedes order-ID routes.
@router.get(P + "/orders/current")
def current_trip(user: User = Depends(current_driver), db: Session = Depends(get_db)):
    driver = service.profile(db, user.id)
    order = service.active_order(db, driver.id)
    return {
        "driver": service.driver_data(db, driver),
        "trip": service.trip_data(order) if order else None,
        "offers": (
            service.offer_data(db, driver.id) if driver.is_online and not order else []
        ),
    }


@router.patch(P + "/orders/{order_id}/step")
def update_step(
    order_id: int,
    payload: DriverStepPayload,
    user: User = Depends(current_driver),
    db: Session = Depends(get_db),
):
    return service.progress(
        db, user, order_id, payload.step, cod_collected=payload.cod_collected
    )


@router.post(
    P + "/orders/{order_id}/complete",
    openapi_extra={
        "requestBody": {
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "properties": {"cod_collected": {"type": "boolean"}},
                    }
                },
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "cod_collected": {"type": "boolean"},
                            "proof": {"type": "string", "format": "binary"},
                        },
                    }
                },
            }
        }
    },
)
async def complete_trip(
    order_id: int,
    request: Request,
    user: User = Depends(current_driver),
    db: Session = Depends(get_db),
):
    name = None
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    try:
        if content_type == "application/json":
            payload = CompleteDeliveryPayload.model_validate(await request.json())
        elif content_type == "multipart/form-data":
            size = request.headers.get("content-length")
            if size and (
                not size.isdecimal() or int(size) > proofs.MAX_BYTES + 1024 * 1024
            ):
                raise HTTPException(413, "Request ảnh quá lớn.")
            async with request.form(max_files=1, max_fields=5) as form:
                if set(form) - {"cod_collected", "proof"}:
                    raise HTTPException(422, "Chỉ nhận cod_collected và proof.")
                value = form.get("cod_collected", "false")
                if value not in ("true", "false"):
                    raise HTTPException(422, "cod_collected phải là true hoặc false.")
                payload = CompleteDeliveryPayload(cod_collected=value == "true")
                file = form.get("proof")
                if file is not None:
                    if not isinstance(file, UploadFile):
                        raise HTTPException(422, "proof phải là file ảnh.")
                    image = await file.read(proofs.MAX_BYTES + 1)
                    name = await run_in_threadpool(proofs.save_proof, image)
        else:
            raise HTTPException(415, "Dùng application/json hoặc multipart/form-data.")
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc
    except ValueError as exc:
        raise HTTPException(422, "Body JSON không hợp lệ.") from exc
    try:
        result = await run_in_threadpool(
            service.complete,
            db,
            user,
            order_id,
            cod_collected=payload.cod_collected,
            proof_name=name,
        )
        if result["idempotent"]:
            proofs.discard(name)
        return result
    except Exception:
        db.rollback()
        if name:
            # If an error happened after commit (e.g. serializing the response),
            # preserve evidence already referenced by the durable delivery row.
            try:
                persisted = db.scalar(
                    select(Delivery.id).where(Delivery.proof_image_url == name)
                )
                if persisted is None:
                    proofs.discard(name)
            except Exception:
                db.rollback()  # uncertain commit: keep the file for reconciliation
        raise


@router.get(P + "/earnings")
def earnings(
    from_date: date | None = None,
    to_date: date | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(current_driver),
    db: Session = Depends(get_db),
):
    driver = service.profile(db, user.id)
    today = datetime.now(ZONE).date()
    start_date, end_date = from_date or today, to_date or from_date or today
    start, end = date_window(start_date, end_date)
    conditions = [
        Delivery.driver_id == driver.id,
        Delivery.status == "DELIVERED",
        Delivery.delivered_at >= start,
        Delivery.delivered_at < end,
    ]
    count, gross, net, cod, bonus = db.execute(
        select(
            func.count(Delivery.id),
            func.coalesce(func.sum(Delivery.shipping_fee), 0),
            func.coalesce(func.sum(Delivery.driver_net_earning), 0),
            func.coalesce(func.sum(Delivery.cod_collected_amount), 0),
            func.coalesce(func.sum(Order.driver_bonus), 0),
        )
        .join(Order, Order.id == Delivery.order_id)
        .where(*conditions)
    ).one()
    rows = db.execute(
        select(Delivery, Order)
        .join(Order, Delivery.order_id == Order.id)
        .where(*conditions)
        .order_by(Delivery.delivered_at.desc(), Delivery.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == user.id))
    return {
        "from_date": start_date.isoformat(),
        "to_date": end_date.isoformat(),
        "timezone": "Asia/Ho_Chi_Minh",
        "currency": "VND",
        "completed_trips": count,
        "gross_shipping_fees": number(gross),
        "platform_commission": number(gross - net + bonus),
        "driver_bonus": number(bonus),
        "net_earnings": number(net),
        "cod_collected": number(cod),
        "wallet_balance": number(wallet.balance) if wallet else 0,
        "wallet_locked_balance": number(wallet.locked_balance) if wallet else 0,
        "wallet_available_balance": (
            number(wallet.balance - wallet.locked_balance) if wallet else 0
        ),
        "items": [
            {
                "order_id": o.id,
                "order_code": o.order_code,
                "delivered_at": d.delivered_at.isoformat(),
                "shipping_fee": number(d.shipping_fee),
                "commission": number(
                    d.shipping_fee - d.driver_net_earning + o.driver_bonus
                ),
                "driver_bonus": number(o.driver_bonus),
                "distance_km": number(d.distance_km),
                "net_earning": number(d.driver_net_earning),
                "cod_collected": number(d.cod_collected_amount),
            }
            for d, o in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": count,
        "total_pages": (count + page_size - 1) // page_size,
    }


@router.get("/api/v1/orders/{order_id}/delivery-proof", tags=["Delivery evidence"])
def download_proof(
    order_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    order = db.get(Order, order_id)
    permitted = bool(
        order
        and (
            user.role == UserRole.ADMIN
            or (user.role == UserRole.CUSTOMER and order.customer_id == user.id)
            or (
                user.role == UserRole.DRIVER
                and order.driver
                and order.driver.user_id == user.id
            )
        )
    )
    if not permitted or not order.delivery:
        raise HTTPException(404, "Không tìm thấy ảnh giao hàng.")
    path = proofs.proof_path(order.delivery.proof_image_url)
    return FileResponse(
        path, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"}
    )
