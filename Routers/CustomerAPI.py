"""16 customer endpoints. Existing HTML page routes remain in Customer.py."""

import asyncio

import anyio
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
)
from sqlalchemy import delete, func, select, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from starlette.concurrency import run_in_threadpool

from app.model.database import SessionLocal, get_db
from app.model.customer import CartItem
from app.model.entities import (
    FoodItem,
    Menu,
    Order,
    OrderItem,
    OrderStatus,
    Restaurant,
    User,
)
from app.model.operations import OrderReview
from app.schemas.customer import (
    AddCartItem,
    CancelOrderPayload,
    CreateOrder,
    UpdateCartItem,
    UpdateProfile,
)
from app.schemas.operations import CreateOrderReviewPayload
from app.services.auth import (
    current_customer,
    decode_signed_token,
    is_token_revoked,
    require_customer,
)
from app.services import customer as service, gps_hub

router = APIRouter(tags=["Customer"])
PREFIX = "/api/v1/customer"
Latitude = Query(default=None, ge=-90, le=90, allow_inf_nan=False)
Longitude = Query(default=None, ge=-180, le=180, allow_inf_nan=False)


@router.get(PREFIX + "/dishes/recommended")
def recommended_dishes(
    latitude: float | None = Latitude,
    longitude: float | None = Longitude,
    limit: int = Query(20, ge=1, le=100),
    page: int = Query(1, ge=1),
    q: str = Query("", max_length=150),
    category: str | None = Query(None, max_length=150),
    sort: str = Query("popular", pattern="^(popular|price|rating)$"),
    db: Session = Depends(get_db),
):
    service.validate_coordinates(latitude, longitude)
    sales = (
        select(
            OrderItem.food_item_id.label("dish_id"),
            func.sum(OrderItem.quantity).label("sold"),
        )
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.status == OrderStatus.COMPLETED)
        .group_by(OrderItem.food_item_id)
        .subquery()
    )
    stmt = (
        select(FoodItem, func.coalesce(sales.c.sold, 0))
        .join(Restaurant, Restaurant.id == FoodItem.restaurant_id)
        .join(Menu, Menu.id == FoodItem.menu_id)
        .outerjoin(sales, sales.c.dish_id == FoodItem.id)
        .where(
            FoodItem.is_active.is_(True),
            FoodItem.is_available.is_(True),
            Menu.is_active.is_(True),
            Restaurant.is_active.is_(True),
            Restaurant.is_open.is_(True),
        )
        .options(joinedload(FoodItem.restaurant))
    )
    if q.strip():
        stmt = stmt.where(
            or_(
                FoodItem.name.icontains(q.strip(), autoescape=True),
                Restaurant.name.icontains(q.strip(), autoescape=True),
            )
        )
    if category:
        stmt = stmt.where(Menu.name == category)
    if latitude is not None:
        # Exact great-circle distance without requiring a new DB extension.
        lat_delta = func.radians(Restaurant.latitude - latitude)
        lon_delta = func.radians(Restaurant.longitude - longitude)
        haversine = func.pow(func.sin(lat_delta / 2), 2) + func.cos(
            func.radians(latitude)
        ) * func.cos(func.radians(Restaurant.latitude)) * func.pow(
            func.sin(lon_delta / 2), 2
        )
        distance = (
            6371.0088
            * 2
            * func.asin(func.sqrt(func.least(1.0, func.greatest(0.0, haversine))))
        )
        stmt = stmt.where(distance <= Restaurant.max_delivery_radius_km)
        if sort == "popular":
            stmt = stmt.order_by(distance)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    if sort == "price":
        stmt = stmt.order_by(
            func.coalesce(FoodItem.discount_price, FoodItem.base_price)
        )
    elif sort == "rating":
        stmt = stmt.order_by(Restaurant.rating_avg.desc())
    stmt = (
        stmt.order_by(
            func.coalesce(sales.c.sold, 0).desc(),
            Restaurant.rating_avg.desc(),
            FoodItem.id,
        )
        .offset((page - 1) * limit)
        .limit(limit)
    )
    return {
        "items": [
            service.dish_data(
                dish, sold_quantity=int(sold), latitude=latitude, longitude=longitude
            )
            for dish, sold in db.execute(stmt)
        ],
        "page": page,
        "page_size": limit,
        "total": total,
        "total_pages": (total + limit - 1) // limit,
        "categories": list(
            db.scalars(
                select(Menu.name)
                .where(Menu.is_active.is_(True))
                .distinct()
                .order_by(Menu.name)
            )
        ),
        "strategy": (
            "nearby_then_bestselling"
            if latitude is not None
            else "bestselling_then_rating"
        ),
    }


@router.get(PREFIX + "/restaurants/featured")
def featured_restaurants(
    latitude: float | None = Latitude,
    longitude: float | None = Longitude,
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    service.validate_coordinates(latitude, longitude)
    # Match the proximity filter used for recommendations; bounded result in SQL.
    stmt = select(Restaurant).where(Restaurant.is_active.is_(True))
    if latitude is not None:
        h = func.pow(
            func.sin(func.radians(Restaurant.latitude - latitude) / 2), 2
        ) + func.cos(func.radians(latitude)) * func.cos(
            func.radians(Restaurant.latitude)
        ) * func.pow(
            func.sin(func.radians(Restaurant.longitude - longitude) / 2), 2
        )
        distance = (
            6371.0088 * 2 * func.asin(func.sqrt(func.least(1.0, func.greatest(0.0, h))))
        )
        stmt = stmt.where(distance <= Restaurant.max_delivery_radius_km).order_by(
            Restaurant.is_open.desc(), distance
        )
    return {
        "items": [
            service.restaurant_data(r, latitude, longitude)
            for r in db.scalars(
                stmt.order_by(
                    Restaurant.rating_avg.desc(),
                    Restaurant.rating_count.desc(),
                    Restaurant.id,
                ).limit(limit)
            )
        ]
    }


@router.get(PREFIX + "/restaurants/{restaurant_id}/menu")
def restaurant_menu(restaurant_id: int, db: Session = Depends(get_db)):
    restaurant = service.active_restaurant(db, restaurant_id)
    menus = db.scalars(
        select(Menu)
        .where(Menu.restaurant_id == restaurant_id, Menu.is_active.is_(True))
        .order_by(Menu.display_order, Menu.id)
    ).all()
    dishes = db.scalars(
        select(FoodItem)
        .where(FoodItem.restaurant_id == restaurant_id, FoodItem.is_active.is_(True))
        .options(joinedload(FoodItem.restaurant))
        .order_by(FoodItem.id)
    ).all()
    return {
        "restaurant": service.restaurant_data(restaurant),
        "categories": [
            {
                "id": m.id,
                "name": m.name,
                "description": m.description,
                "dishes": [service.dish_data(d) for d in dishes if d.menu_id == m.id],
            }
            for m in menus
        ],
    }


@router.get(PREFIX + "/dishes/{dish_id}")
def dish_detail(dish_id: int, db: Session = Depends(get_db)):
    return service.dish_data(service.active_dish(db, dish_id), detail=True)


@router.get(PREFIX + "/cart")
def get_cart(
    latitude: float | None = Latitude,
    longitude: float | None = Longitude,
    user: User = Depends(current_customer),
    db: Session = Depends(get_db),
):
    service.validate_coordinates(latitude, longitude)
    return service.quote_cart(db, user.id, latitude, longitude)


@router.post(PREFIX + "/cart/items", status_code=201)
def add_cart_item(
    payload: AddCartItem,
    user: User = Depends(current_customer),
    db: Session = Depends(get_db),
):
    require_customer(db, user.id, lock=True)
    dish = service.active_dish(db, payload.dish_id, ordering=True)
    service.validate_selections(dish, payload.selected_toppings)
    existing = service.cart_rows(db, user.id)
    if (
        existing
        and db.get(FoodItem, existing[0].dish_id).restaurant_id != dish.restaurant_id
    ):
        raise HTTPException(
            409, "Giỏ đang có món của quán khác. Xóa giỏ trước khi đổi quán."
        )
    toppings = [s.model_dump() for s in payload.selected_toppings]
    toppings_key = sorted((t.get("group", ""), t.get("option", "")) for t in toppings)
    note_key = payload.note or ""
    matched = next(
        (
            row
            for row in existing
            if row.dish_id == payload.dish_id
            and (row.note or "") == note_key
            and sorted(
                (t.get("group", ""), t.get("option", ""))
                for t in (row.selected_toppings or [])
            )
            == toppings_key
        ),
        None,
    )
    if matched is not None:
        new_qty = matched.quantity + payload.quantity
        if new_qty > 99:
            raise HTTPException(
                422, "Tổng số lượng của một món trong giỏ không được vượt quá 99."
            )
        matched.quantity = new_qty
        item = matched
    else:
        item = CartItem(
            customer_id=user.id,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
            selected_toppings=toppings,
            note=payload.note,
        )
        db.add(item)
    db.commit()
    return {"item_id": item.id, "cart": service.quote_cart(db, user.id)}


@router.put(PREFIX + "/cart/items/{item_id}")
def update_cart_item(
    item_id: int,
    payload: UpdateCartItem,
    user: User = Depends(current_customer),
    db: Session = Depends(get_db),
):
    require_customer(db, user.id, lock=True)
    item = db.scalar(
        select(CartItem).where(CartItem.id == item_id, CartItem.customer_id == user.id)
    )
    if item is None:
        raise HTTPException(404, "Không tìm thấy món trong giỏ.")
    dish = service.active_dish(db, item.dish_id, ordering=True)
    changes = payload.model_dump(exclude_unset=True)
    service.validate_selections(
        dish, changes.get("selected_toppings", item.selected_toppings)
    )
    for key, value in changes.items():
        setattr(item, key, value)
    db.commit()
    return service.quote_cart(db, user.id)


@router.delete(PREFIX + "/cart/items/{item_id}")
def remove_cart_item(
    item_id: int, user: User = Depends(current_customer), db: Session = Depends(get_db)
):
    require_customer(db, user.id, lock=True)
    result = db.execute(
        delete(CartItem).where(CartItem.id == item_id, CartItem.customer_id == user.id)
    )
    if not result.rowcount:
        raise HTTPException(404, "Không tìm thấy món trong giỏ.")
    db.commit()
    return service.quote_cart(db, user.id)


@router.delete(PREFIX + "/cart")
def clear_cart(user: User = Depends(current_customer), db: Session = Depends(get_db)):
    require_customer(db, user.id, lock=True)
    db.execute(delete(CartItem).where(CartItem.customer_id == user.id))
    db.commit()
    return service.quote_cart(db, user.id)


@router.post(PREFIX + "/orders", status_code=201)
def create_order(
    payload: CreateOrder,
    user: User = Depends(current_customer),
    db: Session = Depends(get_db),
):
    user = require_customer(db, user.id, lock=True)
    try:
        order = service.checkout(db, user, payload)
    except Exception:
        db.rollback()
        raise
    result = service.order_data(service.owned_order(db, user.id, order.id), detail=True)
    try:
        import anyio
        from Routers.Restaurant import ws_manager

        if ws_manager.active_connections:
            items_summary = ", ".join(
                f"{i['quantity']}x {i['name']}" for i in result.get("items", [])
            )
            anyio.from_thread.run(
                ws_manager.broadcast,
                {
                    "event": "NEW_ORDER",
                    "order_id": result["id"],
                    "order_code": result["order_code"],
                    "restaurant_id": result["restaurant_id"],
                    "items_summary": items_summary,
                    "payment_label": f"{result['payment_method']} ({result['payment_status']})",
                    "total_amount": result["total_amount"],
                    "note": result.get("note") or "",
                    "timestamp": result["created_at"],
                },
            )
    except Exception:
        pass
    return result


@router.post(PREFIX + "/orders/{order_id}/cancel")
def cancel_customer_order(
    order_id: int,
    payload: CancelOrderPayload = CancelOrderPayload(),
    user: User = Depends(current_customer),
    db: Session = Depends(get_db),
):
    return service.cancel_order(db, user, order_id, payload.reason)


@router.post(PREFIX + "/checkout/quote")
def checkout_quote(
    payload: CreateOrder,
    user: User = Depends(current_customer),
    db: Session = Depends(get_db),
):
    from app.services.checkout import CheckoutService

    result = CheckoutService.quote(db, user, payload)
    db.rollback()  # preview never consumes a voucher/payment or holds row locks
    return result


@router.get(PREFIX + "/orders")
def order_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    user: User = Depends(current_customer),
    db: Session = Depends(get_db),
):
    conditions = [Order.customer_id == user.id]
    if status:
        label = status.upper()
        states = service.STATUS_GROUPS.get(label)
        if states is None:
            try:
                states = {OrderStatus(label)}
            except ValueError as exc:
                raise HTTPException(422, "Trạng thái lọc không hợp lệ.") from exc
        conditions.append(Order.status.in_(states))
    total = db.scalar(select(func.count()).select_from(Order).where(*conditions))
    orders = list(
        db.scalars(
            select(Order)
            .where(*conditions)
            .options(joinedload(Order.restaurant))
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    order_ids = [o.id for o in orders]
    reviewed_ids = (
        set(
            db.scalars(
                select(OrderReview.order_id).where(OrderReview.order_id.in_(order_ids))
            )
        )
        if order_ids
        else set()
    )
    return {
        "items": [
            {**service.order_data(o), "reviewed": o.id in reviewed_ids} for o in orders
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    }


@router.get(PREFIX + "/vouchers")
def active_vouchers(db: Session = Depends(get_db)):
    return service.list_active_vouchers(db)


@router.get(PREFIX + "/restaurants/{restaurant_id}/reviews")
def restaurant_reviews(restaurant_id: int, db: Session = Depends(get_db)):
    return service.list_restaurant_reviews(db, restaurant_id)


@router.get(PREFIX + "/orders/{order_id}/tracking")
def track_order(
    order_id: int, user: User = Depends(current_customer), db: Session = Depends(get_db)
):
    return service.tracking_data(service.owned_order(db, user.id, order_id), db=db)


@router.post(PREFIX + "/orders/{order_id}/review", status_code=201)
def review_order(
    order_id: int,
    payload: CreateOrderReviewPayload,
    user: User = Depends(current_customer),
    db: Session = Depends(get_db),
):
    return service.create_order_review(db, user, order_id, payload)


@router.get(PREFIX + "/orders/{order_id}")
def order_detail(
    order_id: int, user: User = Depends(current_customer), db: Session = Depends(get_db)
):
    order = service.owned_order(db, user.id, order_id)
    rev = db.scalar(select(OrderReview).where(OrderReview.order_id == order.id))
    data = service.order_data(order, detail=True)
    data["reviewed"] = rev is not None
    if rev is not None:
        data["review"] = service._review_data(rev, user.full_name)
    return data


@router.get(PREFIX + "/profile")
def get_profile(user: User = Depends(current_customer)):
    return service.profile_data(user)


@router.put(PREFIX + "/profile")
def update_profile(
    payload: UpdateProfile,
    user: User = Depends(current_customer),
    db: Session = Depends(get_db),
):
    user = require_customer(db, user.id, lock=True)
    changes = payload.model_dump(exclude_unset=True)
    if "addresses" in changes:
        changes["addresses"] = [address.model_dump() for address in payload.addresses]
    for key, value in changes.items():
        setattr(user, "delivery_addresses" if key == "addresses" else key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Số điện thoại đã được sử dụng.") from exc
    return service.profile_data(user)


def tracking_snapshot(token: str, order_id: int):
    # A fresh, short session per snapshot prevents stale ORM identity-map data,
    # rechecks token expiry/account status and does not hold a DB connection idle.
    payload = decode_signed_token(token, allowed_purposes={"customer-api-v1"})
    with SessionLocal() as db:
        if is_token_revoked(db, payload["_jti"]):
            raise HTTPException(401, "Token đã đăng xuất hoặc bị thu hồi.")
        user = require_customer(db, payload["sub"])
        if "sv" in payload and payload["sv"] != (user.session_version or 0):
            raise HTTPException(401, "Phiên đăng nhập đã hết hiệu lực.")
        return service.tracking_data(service.owned_order(db, user.id, order_id), db=db)


@router.websocket("/ws/orders/{order_id}/tracking")
async def order_tracking_socket(websocket: WebSocket, order_id: int):
    """First frame: {"token":"<bearer token>"}. Event-driven push (< 1s) with DB fallback."""
    await websocket.accept()
    sub = None
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        if not isinstance(auth, dict) or not isinstance(auth.get("token"), str):
            await websocket.close(code=4401, reason="Cần gửi token ở frame đầu.")
            return
        token = auth["token"]
        sub = gps_hub.subscribe_order(order_id)
        _, wake_event = sub
        while True:
            wake_event.clear()
            snapshot = await run_in_threadpool(tracking_snapshot, token, order_id)
            await websocket.send_json({"event": "TRACKING_UPDATED", **snapshot})
            if snapshot["is_terminal"]:
                await websocket.close(code=1000)
                return
            disconnected = False
            client_pinged = False
            with anyio.move_on_after(0.9):
                async with anyio.create_task_group() as tg:

                    async def _wait_wake():
                        await wake_event.wait()
                        tg.cancel_scope.cancel()

                    async def _wait_recv():
                        nonlocal disconnected, client_pinged
                        try:
                            await websocket.receive_text()
                            client_pinged = True
                        except WebSocketDisconnect:
                            disconnected = True
                        finally:
                            tg.cancel_scope.cancel()

                    tg.start_soon(_wait_wake)
                    tg.start_soon(_wait_recv)
            if disconnected:
                return
            if client_pinged:
                await anyio.sleep(0.2)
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
        if sub is not None:
            gps_hub.unsubscribe_order(order_id, sub)
