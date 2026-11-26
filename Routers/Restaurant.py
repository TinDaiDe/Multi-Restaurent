"""Authenticated merchant API and restaurant-scoped realtime events. No in-memory write fallback."""

import asyncio
from datetime import date
from pathlib import Path
from typing import Optional
from fastapi import (
    APIRouter,
    Depends,
    Request,
    WebSocket,
    WebSocketDisconnect,
    HTTPException,
    Query,
)
from app.templates import templates
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from app.model.database import get_db, SessionLocal
from app.model.entities import Restaurant, User, UserRole, OrderStatus
from app.schemas.merchant import (
    DishAvailabilityPayload,
    MerchantCategoryPayload,
    MerchantDishPayload,
    MerchantDishUpdatePayload,
    MerchantOrderStatusPayload,
    MerchantProfileUpdatePayload,
)
from app.services import (
    auth,
    driver as driver_service,
    gps_hub,
    merchant as merchant_service,
)

router = APIRouter(tags=["Merchant"])


def resolve_merchant_context(
    user: User = Depends(auth.current_merchant), db: Session = Depends(get_db)
):
    return merchant_service.resolve_restaurant(db, user), user.id


class RestaurantConnectionManager:
    def __init__(self):
        self.active_connections = {}
        self.connection_loops = {}

    async def connect(self, ws, restaurant_id):
        self.active_connections[ws] = restaurant_id
        self.connection_loops[ws] = asyncio.get_running_loop()

    def disconnect(self, ws):
        self.active_connections.pop(ws, None)
        self.connection_loops.pop(ws, None)

    def broadcast_sync(self, payload):
        for ws, rid in list(self.active_connections.items()):
            loop = self.connection_loops.get(ws)
            if rid == payload.get("restaurant_id") and loop and not loop.is_closed():
                asyncio.run_coroutine_threadsafe(self._send(ws, payload), loop)

    async def _send(self, ws, payload):
        try:
            await ws.send_json(payload)
        except Exception:
            self.disconnect(ws)

    async def broadcast(self, payload):
        restaurant_id = payload.get("restaurant_id")
        if restaurant_id is None:
            return
        for ws, rid in list(self.active_connections.items()):
            if rid == restaurant_id:
                try:
                    await ws.send_json(payload)
                except Exception:
                    self.disconnect(ws)


ws_manager = RestaurantConnectionManager()


def _ws_context(token):
    payload = auth.decode_signed_token(token, allowed_purposes={"customer-api-v1"})
    with SessionLocal() as db:
        if auth.is_token_revoked(db, payload["_jti"]):
            raise HTTPException(401, "Phiên đã đăng xuất.")
        user = auth.require_role(db, payload["sub"], UserRole.RESTAURANT_MANAGER)
        return merchant_service.resolve_restaurant(db, user).id


@router.websocket("/ws/restaurant/orders")
async def restaurant_orders_ws(websocket: WebSocket):
    await websocket.accept()
    try:
        first = await asyncio.wait_for(websocket.receive_json(), 10)
        token = first.get("token") if isinstance(first, dict) else None
        rid = await run_in_threadpool(_ws_context, token)
        await ws_manager.connect(websocket, rid)
        await websocket.send_json({"event": "CONNECTED", "restaurant_id": rid})
        while True:
            msg = await websocket.receive_json()
            await run_in_threadpool(_ws_context, token)
            if isinstance(msg, dict) and msg.get("action") == "PING":
                await websocket.send_json({"event": "PONG"})
    except HTTPException as exc:
        await websocket.close(code=4401 if exc.status_code == 401 else 4403)
    except (asyncio.TimeoutError, ValueError, TypeError, AttributeError):
        await websocket.close(code=4401)
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect(websocket)


@router.get("/restaurant/orders")
def page_orders(request: Request):
    return templates.TemplateResponse(
        request=request, name="restaurant/orders.html", context={}
    )


@router.get("/restaurant/menu")
def page_menu(request: Request):
    return templates.TemplateResponse(
        request=request, name="restaurant/menu.html", context={}
    )


@router.get("/restaurant/store-info")
def page_store_info(request: Request):
    return templates.TemplateResponse(
        request=request, name="restaurant/store_info.html", context={}
    )


@router.get("/restaurant/revenue")
def page_revenue(request: Request):
    return templates.TemplateResponse(
        request=request, name="restaurant/revenue.html", context={}
    )


# STT 22: GET /api/v1/merchant/orders — Bảng đơn hàng trực tiếp (Pending, Preparing, Ready)
@router.get("/api/v1/merchant/orders")
def get_merchant_live_orders(
    status: Optional[str] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, _ = ctx
    return merchant_service.list_orders(
        db,
        restaurant,
        status=status,
        from_date=from_date,
        to_date=to_date,
        page=page,
        page_size=page_size,
    )


# STT 23: PATCH /api/v1/merchant/orders/{order_id}/status — Nhận / Từ chối đơn hàng
@router.patch("/api/v1/merchant/orders/{order_id}/status")
async def update_merchant_order_status(
    order_id: str,
    payload: MerchantOrderStatusPayload,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, actor_id = ctx
    response = merchant_service.transition_order(
        db, restaurant, actor_id, order_id, payload.status, payload.reason
    )
    if response["status"] in {"REJECTED", "CANCELLED"}:
        # Shared cancellation service already committed and notified every channel.
        return response
    await ws_manager.broadcast(
        {"event": "ORDER_UPDATED", "restaurant_id": restaurant.id, **response}
    )
    gps_hub.notify_order(response["order_id"])
    if response["status"] in {
        "CONFIRMED",
        "PREPARING",
        "READY_FOR_PICKUP",
        "WAITING_FOR_DRIVER",
    }:
        matched_drivers = driver_service.dispatch_order_to_nearby_drivers(
            db, response["order_id"]
        )
        for drv_id in matched_drivers:
            await gps_hub.push_to_driver(
                drv_id,
                {"event": "NEW_OFFER", "offers": driver_service.offer_data(db, drv_id)},
            )
    await gps_hub.broadcast_admin(
        {"event": "ORDER_UPDATED", "restaurant_id": restaurant.id, **response}
    )
    return response


# STT 24: POST /api/v1/merchant/orders/{order_id}/ready — Cập nhật hoàn tất chế biến (READY_FOR_PICKUP)
@router.post("/api/v1/merchant/orders/{order_id}/ready")
async def mark_merchant_order_ready(
    order_id: str,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, actor_id = ctx
    response = merchant_service.transition_order(
        db, restaurant, actor_id, order_id, OrderStatus.READY_FOR_PICKUP.value
    )
    await ws_manager.broadcast(
        {"event": "ORDER_UPDATED", "restaurant_id": restaurant.id, **response}
    )
    gps_hub.notify_order(response["order_id"])
    matched_drivers = driver_service.dispatch_order_to_nearby_drivers(
        db, response["order_id"]
    )
    for drv_id in matched_drivers:
        await gps_hub.push_to_driver(
            drv_id,
            {"event": "NEW_OFFER", "offers": driver_service.offer_data(db, drv_id)},
        )
    await gps_hub.broadcast_admin({"event": "ORDER_READY", **response})
    return response


# STT 25: GET & POST /api/v1/merchant/categories — Quản lý danh mục món
@router.get("/api/v1/merchant/categories")
def list_merchant_categories(
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, _ = ctx
    return merchant_service.list_categories(db, restaurant)


@router.post("/api/v1/merchant/categories", status_code=201)
def create_merchant_category(
    payload: MerchantCategoryPayload,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, _ = ctx
    return merchant_service.create_category(db, restaurant, payload)


@router.put("/api/v1/merchant/categories/{category_id}")
def update_merchant_category(
    category_id: int,
    payload: MerchantCategoryPayload,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    return merchant_service.update_category(db, ctx[0], ctx[1], category_id, payload)


@router.delete("/api/v1/merchant/categories/{category_id}")
def delete_merchant_category(
    category_id: int,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    return merchant_service.update_category(db, ctx[0], ctx[1], category_id)


# STT 26: GET /api/v1/merchant/dishes — Danh sách thực đơn quán
@router.get("/api/v1/merchant/dishes")
def list_merchant_dishes(
    category: Optional[str] = None,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, _ = ctx
    return merchant_service.list_dishes(db, restaurant, category=category)


# STT 27: POST /api/v1/merchant/dishes — Thêm món ăn mới
@router.post("/api/v1/merchant/dishes", status_code=201)
def create_merchant_dish(
    payload: MerchantDishPayload,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, actor_id = ctx
    return merchant_service.create_dish(db, restaurant, actor_id, payload)


# STT 28: PUT /api/v1/merchant/dishes/{dish_id} — Cập nhật món / Topping
@router.put("/api/v1/merchant/dishes/{dish_id}")
def update_merchant_dish(
    dish_id: int,
    payload: MerchantDishUpdatePayload,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, actor_id = ctx
    return merchant_service.update_dish(db, restaurant, actor_id, dish_id, payload)


# STT 29: PATCH /api/v1/merchant/dishes/{dish_id}/availability — Bật/Tắt trạng thái còn món
@router.patch("/api/v1/merchant/dishes/{dish_id}/availability")
def patch_merchant_dish_availability(
    dish_id: int,
    payload: DishAvailabilityPayload,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, actor_id = ctx
    return merchant_service.set_dish_availability(
        db, restaurant, actor_id, dish_id, payload.is_available
    )


# STT 30: DELETE /api/v1/merchant/dishes/{dish_id} — Xóa món khỏi thực đơn
@router.delete("/api/v1/merchant/dishes/{dish_id}")
def delete_merchant_dish(
    dish_id: int,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, actor_id = ctx
    return merchant_service.delete_dish(db, restaurant, actor_id, dish_id)


# STT 31: GET & PUT /api/v1/merchant/profile — Cấu hình quán & giờ mở cửa
@router.get("/api/v1/merchant/profile")
def get_merchant_profile(
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
):
    restaurant, _ = ctx
    return {"ok": True, "profile": merchant_service.format_profile(restaurant)}


@router.put("/api/v1/merchant/profile")
def update_merchant_profile(
    payload: MerchantProfileUpdatePayload,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, actor_id = ctx
    return merchant_service.update_profile(db, restaurant, actor_id, payload)


# STT 32: GET /api/v1/merchant/analytics/revenue — Doanh thu & Lịch sử bán lẻ
@router.get("/api/v1/merchant/analytics/revenue")
def get_merchant_analytics_revenue(
    date_filter: str = "all",
    shift: str = "all",
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    ctx: tuple[Restaurant, int] = Depends(resolve_merchant_context),
    db: Session = Depends(get_db),
):
    restaurant, _ = ctx
    return merchant_service.analytics_revenue(
        db,
        restaurant,
        date_filter=date_filter,
        shift=shift,
        from_date=from_date,
        to_date=to_date,
    )
