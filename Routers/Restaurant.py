from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app.services.order_state_machine import (
    ActorRole,
    InvalidOrderTransitionError,
    OrderAggregate,
    OrderStateMachine,
    OrderStatus,
    OrderValidationError,
)

router = APIRouter()
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "public" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


class RestaurantConnectionManager:
    """Quản lý kết nối WebSocket thời gian thực cho Dashboard Nhà hàng (STT 31 & STT 42)."""

    def __init__(self) -> None:
        self.active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.active_connections.discard(websocket)

    async def broadcast(self, payload: dict) -> None:
        stale: List[WebSocket] = []
        for ws in list(self.active_connections):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)


ws_manager = RestaurantConnectionManager()

# Bộ nhớ đệm trạng thái đơn & món ăn phục vụ tương tác trực tiếp trên UI & kiểm thử tích hợp API
LIVE_ORDERS: Dict[str, OrderAggregate] = {
    "ORD-2026-089": OrderAggregate("ORD-2026-089", customer_id=4, restaurant_id=1, total_amount=203000, status=OrderStatus.PENDING_CONFIRMATION),
    "ORD-2026-090": OrderAggregate("ORD-2026-090", customer_id=4, restaurant_id=1, total_amount=101000, status=OrderStatus.PENDING_CONFIRMATION),
    "ORD-2026-087": OrderAggregate("ORD-2026-087", customer_id=4, restaurant_id=1, total_amount=171000, status=OrderStatus.PREPARING, driver_id=1),
    "ORD-2026-086": OrderAggregate("ORD-2026-086", customer_id=4, restaurant_id=1, total_amount=134000, status=OrderStatus.READY_FOR_PICKUP, driver_id=1),
}

MENU_AVAILABILITY: Dict[int, bool] = {1: True, 2: True, 3: False, 4: True}

MERCHANT_CATEGORIES: List[dict] = [
    {"id": 1, "name": "Cơm chính", "slug": "com-chinh", "dish_count": 2},
    {"id": 2, "name": "Món mặn & Canh", "slug": "mon-man-canh", "dish_count": 1},
    {"id": 3, "name": "Thức uống", "slug": "thuc-uong", "dish_count": 1},
]

MERCHANT_DISHES: Dict[int, dict] = {
    1: {
        "id": 1,
        "name": "Cơm gà nướng mật ong",
        "category": "Cơm chính",
        "price": 59000,
        "image_url": "https://images.unsplash.com/photo-1512058564366-18510be2db19?auto=format&fit=crop&w=600&q=80",
        "toppings": [{"name": "Trứng ốp la", "price": 10000}, {"name": "Thêm đùi gà", "price": 25000}],
        "is_available": True,
    },
    2: {
        "id": 2,
        "name": "Cơm cá hồi áp chảo sốt chanh",
        "category": "Cơm chính",
        "price": 89000,
        "image_url": "https://images.unsplash.com/photo-1467003909585-2f8a72700288?auto=format&fit=crop&w=600&q=80",
        "toppings": [{"name": "Sốt chanh dây thêm", "price": 8000}],
        "is_available": True,
    },
    3: {
        "id": 3,
        "name": "Cơm bò lúc lắc tiêu xanh",
        "category": "Cơm chính",
        "price": 75000,
        "image_url": "https://images.unsplash.com/photo-1544025162-d76694265947?auto=format&fit=crop&w=600&q=80",
        "toppings": [{"name": "Phô mai đút lò", "price": 15000}],
        "is_available": False,
    },
    4: {
        "id": 4,
        "name": "Trà đào cam sả hạt chia",
        "category": "Thức uống",
        "price": 35000,
        "image_url": "https://images.unsplash.com/photo-1556679343-c7306c1976bc?auto=format&fit=crop&w=600&q=80",
        "toppings": [{"name": "Thêm đào miếng", "price": 10000}],
        "is_available": True,
    },
}

MERCHANT_PROFILE: dict = {
    "restaurant_id": 1,
    "name": "Bếp Nhà Lá — Cơm Văn Phòng & Healthy",
    "phone": "0909 123 456",
    "address": "19 Nguyễn Hữu Thọ, Phường Tân Phong, Quận 7, TP.HCM",
    "latitude": 10.7326,
    "longitude": 106.6998,
    "open_time": "07:00",
    "close_time": "21:30",
    "is_accepting_orders": True,
    "prep_time_minutes": 15,
}

COMPLETED_ORDERS_HISTORY = [
    {"order_code": "#ORD-2026-085", "time": "11:20 • 06/11/2026", "date": "2026-11-06", "shift": "morning", "items": "2x Cơm gà nướng mật ong", "driver": "Lê Hoàng Nam", "subtotal": 118000, "status": "DELIVERED"},
    {"order_code": "#ORD-2026-082", "time": "10:45 • 06/11/2026", "date": "2026-11-06", "shift": "morning", "items": "1x Cơm cá hồi áp chảo, 1x Trà đào", "driver": "Phạm Quốc Bảo", "subtotal": 124000, "status": "DELIVERED"},
    {"order_code": "#ORD-2026-079", "time": "18:30 • 06/11/2026", "date": "2026-11-06", "shift": "evening", "items": "3x Cơm bò lúc lắc tiêu xanh, 2x Trà đào", "driver": "Trần Văn Bình", "subtotal": 295000, "status": "DELIVERED"},
    {"order_code": "#ORD-2026-071", "time": "19:15 • 05/11/2026", "date": "2026-11-05", "shift": "evening", "items": "2x Cơm cá hồi áp chảo sốt chanh", "driver": "Lê Hoàng Nam", "subtotal": 178000, "status": "DELIVERED"},
]


class OrderTransitionPayload(BaseModel):
    target_status: str
    reason: Optional[str] = None


class MerchantOrderStatusPayload(BaseModel):
    status: str
    reason: Optional[str] = None


class MerchantCategoryPayload(BaseModel):
    name: str
    slug: Optional[str] = None


class MerchantDishPayload(BaseModel):
    name: str
    category: str = "Cơm chính"
    price: int
    image_url: Optional[str] = None
    toppings: List[dict] = []
    is_available: bool = True


class MerchantDishUpdatePayload(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    price: Optional[int] = None
    image_url: Optional[str] = None
    toppings: Optional[List[dict]] = None
    is_available: Optional[bool] = None


class MerchantProfileUpdatePayload(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    open_time: Optional[str] = None
    close_time: Optional[str] = None
    is_accepting_orders: Optional[bool] = None
    prep_time_minutes: Optional[int] = None


class DishAvailabilityPayload(BaseModel):
    is_available: bool


class SimulateIncomingOrderPayload(BaseModel):
    order_code: Optional[str] = None
    items_summary: str = "2x Cơm gà nướng mật ong (Cỡ Lớn), 1x Trà đào cam sả"
    payment_label: str = "Đã trả VNPay"
    total_amount: int = 168000
    note: str = "Giao nhanh giờ nghỉ trưa"


@router.get("/restaurant/orders")
async def orders(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="restaurant/orders.html",
        context={},
    )


@router.get("/restaurant/menu")
async def menu(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="restaurant/menu.html",
        context={},
    )


@router.get("/restaurant/store-info")
async def store_info(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="restaurant/store_info.html",
        context={},
    )


@router.get("/restaurant/revenue")
async def revenue(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="restaurant/revenue.html",
        context={},
    )


@router.websocket("/ws/restaurant/orders")
async def restaurant_orders_ws(websocket: WebSocket):
    await ws_manager.connect(websocket)
    await websocket.send_json({
        "event": "CONNECTED",
        "channel": "restaurant_orders",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    try:
        while True:
            message = await websocket.receive_json()
            action = message.get("action")
            if action == "PING":
                await websocket.send_json({
                    "event": "PONG",
                    "client_ts": message.get("client_ts"),
                    "server_ts": datetime.now(timezone.utc).isoformat(),
                })
            elif action == "SIMULATE_NEW_ORDER":
                code = message.get("order_code") or f"ORD-2026-{91 + len(LIVE_ORDERS):03d}"
                LIVE_ORDERS[code] = OrderAggregate(
                    order_code=code,
                    customer_id=4,
                    restaurant_id=1,
                    total_amount=float(message.get("total_amount", 168000)),
                    status=OrderStatus.PENDING_CONFIRMATION,
                )
                await ws_manager.broadcast({
                    "event": "NEW_ORDER",
                    "order_code": code,
                    "items_summary": message.get("items_summary", "1x Cơm gà nướng mật ong, 1x Trà đào cam sả"),
                    "payment_label": message.get("payment_label", "Đã trả VNPay"),
                    "total_amount": message.get("total_amount", 168000),
                    "note": message.get("note", "Ít cay, thêm muỗng nĩa"),
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


@router.post("/api/restaurant/orders/simulate")
async def simulate_new_order(payload: SimulateIncomingOrderPayload):
    code = (payload.order_code or f"ORD-2026-{91 + len(LIVE_ORDERS):03d}").lstrip("#")
    LIVE_ORDERS[code] = OrderAggregate(
        order_code=code,
        customer_id=4,
        restaurant_id=1,
        total_amount=float(payload.total_amount),
        status=OrderStatus.PENDING_CONFIRMATION,
    )
    event_data = {
        "event": "NEW_ORDER",
        "order_code": code,
        "items_summary": payload.items_summary,
        "payment_label": payload.payment_label,
        "total_amount": payload.total_amount,
        "note": payload.note,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    await ws_manager.broadcast(event_data)
    return {"ok": True, "order": event_data}


@router.post("/api/restaurant/orders/{order_code}/transition")
async def transition_restaurant_order(order_code: str, payload: OrderTransitionPayload):
    clean_code = order_code.lstrip("#")
    order = LIVE_ORDERS.get(clean_code)
    if order is None:
        order = OrderAggregate(order_code=clean_code, customer_id=4, restaurant_id=1, total_amount=150000)
        LIVE_ORDERS[clean_code] = order

    try:
        OrderStateMachine.transition(
            order=order,
            target_status=payload.target_status,
            actor_role=ActorRole.RESTAURANT_MANAGER,
            reason=payload.reason,
        )
    except (InvalidOrderTransitionError, OrderValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    response = {
        "ok": True,
        "order_code": clean_code,
        "status": order.status.value,
        "reason": order.reject_or_cancel_reason,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    await ws_manager.broadcast({"event": "ORDER_UPDATED", **response})
    return response


@router.patch("/api/restaurant/menu/{item_id}/availability")
async def toggle_menu_availability(item_id: int, payload: DishAvailabilityPayload):
    MENU_AVAILABILITY[item_id] = payload.is_available
    return {
        "ok": True,
        "item_id": item_id,
        "is_available": payload.is_available,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/api/restaurant/revenue-summary")
async def get_revenue_summary(date_filter: str = "all", shift: str = "all"):
    rows = COMPLETED_ORDERS_HISTORY
    if date_filter != "all":
        rows = [r for r in rows if r["date"] == date_filter]
    if shift != "all":
        rows = [r for r in rows if r["shift"] == shift]

    gross = sum(r["subtotal"] for r in rows)
    commission = round(gross * 0.15)
    net = gross - commission
    return {
        "ok": True,
        "orders_count": len(rows),
        "gross_revenue": gross,
        "platform_commission": commission,
        "net_payout": net,
        "orders": rows,
    }


# ==============================================================================
# CHUẨN HÓA 11 RESTFUL API PHÂN HỆ NHÀ HÀNG (MERCHANT API v1 — STT 22 ĐẾN STT 32)
# ==============================================================================

# STT 22: GET /api/v1/merchant/orders — Bảng đơn hàng trực tiếp (Pending, Preparing, Ready)
@router.get("/api/v1/merchant/orders")
async def get_merchant_live_orders(status: Optional[str] = None):
    orders_list = []
    for code, agg in LIVE_ORDERS.items():
        if status and agg.status.value != status.upper():
            continue
        orders_list.append({
            "order_code": code,
            "customer_id": agg.customer_id,
            "restaurant_id": agg.restaurant_id,
            "driver_id": agg.driver_id,
            "total_amount": agg.total_amount,
            "status": agg.status.value,
            "reject_or_cancel_reason": agg.reject_or_cancel_reason,
        })
    return {
        "ok": True,
        "total": len(orders_list),
        "orders": orders_list,
    }


# STT 23: PATCH /api/v1/merchant/orders/{order_id}/status — Nhận / Từ chối đơn hàng
@router.patch("/api/v1/merchant/orders/{order_id}/status")
async def update_merchant_order_status(order_id: str, payload: MerchantOrderStatusPayload):
    status_map = {
        "ACCEPTED": OrderStatus.PREPARING.value,
        "PREPARING": OrderStatus.PREPARING.value,
        "REJECTED": OrderStatus.REJECTED.value,
        "CANCELLED": OrderStatus.CANCELLED.value,
        "READY_FOR_PICKUP": OrderStatus.READY_FOR_PICKUP.value,
    }
    raw_status = payload.status.strip().upper()
    mapped_target = status_map.get(raw_status, raw_status)
    return await transition_restaurant_order(
        order_code=order_id,
        payload=OrderTransitionPayload(target_status=mapped_target, reason=payload.reason),
    )


# STT 24: POST /api/v1/merchant/orders/{order_id}/ready — Cập nhật hoàn tất chế biến (READY_FOR_PICKUP)
@router.post("/api/v1/merchant/orders/{order_id}/ready")
async def mark_merchant_order_ready(order_id: str):
    return await transition_restaurant_order(
        order_code=order_id,
        payload=OrderTransitionPayload(target_status=OrderStatus.READY_FOR_PICKUP.value),
    )


# STT 25: GET & POST /api/v1/merchant/categories — Quản lý danh mục món
@router.get("/api/v1/merchant/categories")
async def list_merchant_categories():
    return {
        "ok": True,
        "total": len(MERCHANT_CATEGORIES),
        "categories": MERCHANT_CATEGORIES,
    }


@router.post("/api/v1/merchant/categories", status_code=201)
async def create_merchant_category(payload: MerchantCategoryPayload):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Tên danh mục không được để trống.")
    slug = payload.slug or name.lower().replace(" ", "-")
    new_cat = {
        "id": len(MERCHANT_CATEGORIES) + 1,
        "name": name,
        "slug": slug,
        "dish_count": 0,
    }
    MERCHANT_CATEGORIES.append(new_cat)
    return {"ok": True, "category": new_cat}


# STT 26: GET /api/v1/merchant/dishes — Danh sách thực đơn quán
@router.get("/api/v1/merchant/dishes")
async def list_merchant_dishes(category: Optional[str] = None):
    dishes = []
    for dish_id, dish in MERCHANT_DISHES.items():
        merged = {**dish, "is_available": MENU_AVAILABILITY.get(dish_id, dish.get("is_available", True))}
        if category and merged["category"].lower() != category.strip().lower():
            continue
        dishes.append(merged)
    return {
        "ok": True,
        "total": len(dishes),
        "dishes": dishes,
    }


# STT 27: POST /api/v1/merchant/dishes — Thêm món ăn mới
@router.post("/api/v1/merchant/dishes", status_code=201)
async def create_merchant_dish(payload: MerchantDishPayload):
    if payload.price <= 0:
        raise HTTPException(status_code=400, detail="Giá bán món ăn phải lớn hơn 0.")
    next_id = max(MERCHANT_DISHES.keys(), default=0) + 1
    new_dish = {
        "id": next_id,
        "name": payload.name.strip(),
        "category": payload.category.strip(),
        "price": payload.price,
        "image_url": payload.image_url or "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=600&q=80",
        "toppings": payload.toppings,
        "is_available": payload.is_available,
    }
    MERCHANT_DISHES[next_id] = new_dish
    MENU_AVAILABILITY[next_id] = payload.is_available
    return {"ok": True, "dish": new_dish}


# STT 28: PUT /api/v1/merchant/dishes/{dish_id} — Cập nhật món / Topping
@router.put("/api/v1/merchant/dishes/{dish_id}")
async def update_merchant_dish(dish_id: int, payload: MerchantDishUpdatePayload):
    if dish_id not in MERCHANT_DISHES:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy món ăn ID={dish_id}.")
    dish = MERCHANT_DISHES[dish_id]
    if payload.name is not None:
        dish["name"] = payload.name.strip()
    if payload.category is not None:
        dish["category"] = payload.category.strip()
    if payload.price is not None:
        if payload.price <= 0:
            raise HTTPException(status_code=400, detail="Giá bán phải lớn hơn 0.")
        dish["price"] = payload.price
    if payload.image_url is not None:
        dish["image_url"] = payload.image_url
    if payload.toppings is not None:
        dish["toppings"] = payload.toppings
    if payload.is_available is not None:
        dish["is_available"] = payload.is_available
        MENU_AVAILABILITY[dish_id] = payload.is_available
    return {"ok": True, "dish": dish}


# STT 29: PATCH /api/v1/merchant/dishes/{dish_id}/availability — Bật/Tắt trạng thái còn món
@router.patch("/api/v1/merchant/dishes/{dish_id}/availability")
async def patch_merchant_dish_availability(dish_id: int, payload: DishAvailabilityPayload):
    if dish_id in MERCHANT_DISHES:
        MERCHANT_DISHES[dish_id]["is_available"] = payload.is_available
    return await toggle_menu_availability(item_id=dish_id, payload=payload)


# STT 30: DELETE /api/v1/merchant/dishes/{dish_id} — Xóa món khỏi thực đơn
@router.delete("/api/v1/merchant/dishes/{dish_id}")
async def delete_merchant_dish(dish_id: int):
    if dish_id not in MERCHANT_DISHES:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy món ăn ID={dish_id}.")
    removed = MERCHANT_DISHES.pop(dish_id)
    MENU_AVAILABILITY.pop(dish_id, None)
    return {"ok": True, "deleted_id": dish_id, "dish": removed}


# STT 31: GET & PUT /api/v1/merchant/profile — Cấu hình quán & giờ mở cửa
@router.get("/api/v1/merchant/profile")
async def get_merchant_profile():
    return {"ok": True, "profile": MERCHANT_PROFILE}


@router.put("/api/v1/merchant/profile")
async def update_merchant_profile(payload: MerchantProfileUpdatePayload):
    updates = payload.model_dump(exclude_none=True)
    MERCHANT_PROFILE.update(updates)
    return {"ok": True, "profile": MERCHANT_PROFILE}


# STT 32: GET /api/v1/merchant/analytics/revenue — Doanh thu & Lịch sử bán lẻ
@router.get("/api/v1/merchant/analytics/revenue")
async def get_merchant_analytics_revenue(date_filter: str = "all", shift: str = "all"):
    return await get_revenue_summary(date_filter=date_filter, shift=shift)

