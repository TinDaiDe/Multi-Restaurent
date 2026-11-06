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

COMPLETED_ORDERS_HISTORY = [
    {"order_code": "#ORD-2026-085", "time": "11:20 • 06/11/2026", "date": "2026-11-06", "shift": "morning", "items": "2x Cơm gà nướng mật ong", "driver": "Lê Hoàng Nam", "subtotal": 118000, "status": "DELIVERED"},
    {"order_code": "#ORD-2026-082", "time": "10:45 • 06/11/2026", "date": "2026-11-06", "shift": "morning", "items": "1x Cơm cá hồi áp chảo, 1x Trà đào", "driver": "Phạm Quốc Bảo", "subtotal": 124000, "status": "DELIVERED"},
    {"order_code": "#ORD-2026-079", "time": "18:30 • 06/11/2026", "date": "2026-11-06", "shift": "evening", "items": "3x Cơm bò lúc lắc tiêu xanh, 2x Trà đào", "driver": "Trần Văn Bình", "subtotal": 295000, "status": "DELIVERED"},
    {"order_code": "#ORD-2026-071", "time": "19:15 • 05/11/2026", "date": "2026-11-05", "shift": "evening", "items": "2x Cơm cá hồi áp chảo sốt chanh", "driver": "Lê Hoàng Nam", "subtotal": 178000, "status": "DELIVERED"},
]


class OrderTransitionPayload(BaseModel):
    target_status: str
    reason: Optional[str] = None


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
