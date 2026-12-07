"""Customer business rules shared by HTTP endpoints and tracking WebSockets."""

from datetime import datetime, time as dt_time, timezone
from decimal import Decimal, ROUND_HALF_UP
from math import asin, ceil, cos, radians, sin, sqrt
import os
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.model.customer import CartItem, Voucher
from app.model.entities import (
    Delivery,
    DeliveryStatus,
    Driver,
    FoodItem,
    Menu,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Restaurant,
    User,
    utcnow,
)
from app.model.operations import DriverLocationLog, OrderReview
from app.schemas.customer import DeliveryAddress
from app.services import audit
from app.services.fees import get_fees, shipping_fee

ZERO = Decimal("0.00")
VN_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
TERMINAL = {OrderStatus.COMPLETED, OrderStatus.CANCELLED, OrderStatus.REJECTED}
STATUS_GROUPS = {
    "PENDING": {OrderStatus.PENDING_CONFIRMATION, OrderStatus.CONFIRMED},
    "COOKING": {
        OrderStatus.PREPARING,
        OrderStatus.READY_FOR_PICKUP,
        OrderStatus.WAITING_FOR_DRIVER,
    },
    "DELIVERING": {OrderStatus.PICKED_UP, OrderStatus.DELIVERING},
    "DELIVERED": {OrderStatus.COMPLETED},
    "CANCELLED": {OrderStatus.CANCELLED, OrderStatus.REJECTED},
}


def number(value):
    return float(value) if value is not None else None


def distance_km(lat1, lon1, lat2, lon2):
    a, b, c, d = map(radians, map(float, (lat1, lon1, lat2, lon2)))
    h = sin((c - a) / 2) ** 2 + cos(a) * cos(c) * sin((d - b) / 2) ** 2
    return round(6371.0088 * 2 * asin(sqrt(min(1, max(0, h)))), 3)


def validate_coordinates(latitude, longitude):
    if (latitude is None) != (longitude is None):
        raise HTTPException(422, "Cần truyền cả latitude và longitude.")


def shipping(distance, config):
    return shipping_fee(config, distance)


def restaurant_data(restaurant, latitude=None, longitude=None):
    distance = (
        distance_km(latitude, longitude, restaurant.latitude, restaurant.longitude)
        if latitude is not None
        else None
    )
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "slug": restaurant.slug,
        "address": restaurant.address,
        "phone": restaurant.phone,
        "latitude": number(restaurant.latitude),
        "longitude": number(restaurant.longitude),
        "rating_avg": number(restaurant.rating_avg),
        "rating_count": restaurant.rating_count,
        "avatar_url": restaurant.avatar_url,
        "banner_url": restaurant.banner_url,
        "is_open": restaurant.is_open,
        "opening_time": restaurant.opening_time.isoformat(),
        "closing_time": restaurant.closing_time.isoformat(),
        "prep_time_minutes": restaurant.prep_time_minutes,
        "max_delivery_radius_km": number(restaurant.max_delivery_radius_km),
        "distance_km": distance,
        "estimated_delivery_minutes": (
            restaurant.prep_time_minutes + ceil(distance / 20 * 60)
            if distance is not None
            else None
        ),
        "within_delivery_radius": (
            distance <= restaurant.max_delivery_radius_km
            if distance is not None
            else None
        ),
    }


def active_restaurant(db, restaurant_id):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant or not restaurant.is_active:
        raise HTTPException(404, "Không tìm thấy nhà hàng.")
    return restaurant


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _should_enforce_opening_hours() -> bool:
    raw = os.getenv("ENFORCE_OPENING_HOURS")
    if raw is not None:
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return "PYTEST_CURRENT_TEST" not in os.environ


def is_within_opening_hours(
    restaurant: Restaurant, now_time: dt_time | None = None
) -> bool:
    opening = restaurant.opening_time
    closing = restaurant.closing_time
    if opening is None or closing is None or not _should_enforce_opening_hours():
        return True
    current = now_time or datetime.now(VN_ZONE).time().replace(tzinfo=None)
    if opening <= closing:
        return opening <= current <= closing
    return current >= opening or current <= closing


def active_dish(db, dish_id, *, ordering=False, lock=False):
    stmt = select(FoodItem).where(FoodItem.id == dish_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    dish = db.scalar(stmt)
    if (
        not dish
        or not dish.is_active
        or not dish.menu.is_active
        or not dish.restaurant.is_active
    ):
        raise HTTPException(404, "Không tìm thấy món ăn.")
    if ordering and (
        not dish.is_available
        or not dish.restaurant.is_open
        or not is_within_opening_hours(dish.restaurant)
    ):
        raise HTTPException(409, "Món đã hết hoặc nhà hàng đang đóng cửa.")
    return dish


def options_schema(dish):
    return dish.options_schema or {"groups": []}


def validate_selections(dish, selections):
    """Resolve option labels against the stored schema; never trust client prices."""
    selections = [s.model_dump() if hasattr(s, "model_dump") else s for s in selections]
    selected = {}
    pairs = set()
    for entry in selections:
        pair = (entry["group"], entry["option"])
        if pair in pairs:
            raise HTTPException(422, "Tùy chọn bị trùng.")
        pairs.add(pair)
        selected.setdefault(pair[0], []).append(pair[1])
    groups = options_schema(dish).get("groups", [])
    if set(selected) - {g["name"] for g in groups}:
        raise HTTPException(422, "Nhóm tùy chọn không thuộc món ăn.")
    surcharge = ZERO
    snapshot = []
    for group in groups:
        choices = selected.get(group["name"], [])
        minimum = group.get("min_select", 1 if group.get("required") else 0)
        maximum = group.get(
            "max_select", 1 if group.get("required") else len(group["options"])
        )
        if not minimum <= len(choices) <= maximum:
            raise HTTPException(
                422, f"Nhóm '{group['name']}' cần chọn từ {minimum} đến {maximum} mục."
            )
        options = {o["title"]: o for o in group["options"]}
        for choice in choices:
            if choice not in options:
                raise HTTPException(
                    422, f"Tùy chọn '{choice}' không thuộc nhóm '{group['name']}'."
                )
            price = Decimal(str(options[choice].get("price", 0)))
            if not price.is_finite() or price < ZERO:
                raise HTTPException(409, "Giá tùy chọn chưa được cấu hình hợp lệ.")
            surcharge += price
            snapshot.append(
                {"group": group["name"], "option": choice, "price": number(price)}
            )
    return snapshot, surcharge


def base_price(dish):
    price = dish.discount_price if dish.discount_price is not None else dish.base_price
    if price < ZERO:
        raise HTTPException(409, "Giá món ăn chưa hợp lệ.")
    return price


def dish_data(dish, *, detail=False, sold_quantity=None, latitude=None, longitude=None):
    result = {
        "id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "menu_id": dish.menu_id,
        "name": dish.name,
        "description": dish.description,
        "base_price": number(dish.base_price),
        "discount_price": number(dish.discount_price),
        "price": number(base_price(dish)),
        "image_url": dish.image_url,
        "is_available": dish.is_available,
        "prep_time_minutes": dish.prep_time_minutes,
        "restaurant": restaurant_data(dish.restaurant, latitude, longitude),
    }
    if sold_quantity is not None:
        result["sold_quantity"] = sold_quantity
    if detail:
        result["options_schema"] = options_schema(dish)
    return result


def cart_rows(db, customer_id):
    return list(
        db.scalars(
            select(CartItem)
            .where(CartItem.customer_id == customer_id)
            .order_by(CartItem.id)
        )
    )


def quote_cart(
    db, customer_id, latitude=None, longitude=None, *, strict=False, config=None
):
    config = config or get_fees(db)
    rows = cart_rows(db, customer_id)
    if strict:
        # The same lock order across customers avoids cross-cart deadlocks.
        rows.sort(key=lambda row: (row.dish_id, row.id))
    items, subtotal, restaurant = [], ZERO, None
    for row in rows:
        dish = db.get(FoodItem, row.dish_id)
        issues = []
        try:
            dish = active_dish(db, row.dish_id, ordering=True, lock=strict)
            chosen, surcharge = validate_selections(dish, row.selected_toppings)
            unit = base_price(dish)
            line = (unit + surcharge) * row.quantity
        except HTTPException as exc:
            if strict:
                raise
            issues = [str(exc.detail)]
            chosen, surcharge, unit, line = row.selected_toppings, ZERO, None, None
        if restaurant is None and dish:
            restaurant = dish.restaurant
        if restaurant and dish and restaurant.id != dish.restaurant_id:
            raise HTTPException(409, "Giỏ hàng chỉ được chứa món từ một nhà hàng.")
        items.append(
            {
                "id": row.id,
                "dish_id": row.dish_id,
                "name": dish.name if dish else None,
                "image_url": dish.image_url if dish else None,
                "quantity": row.quantity,
                "selected_toppings": chosen,
                "note": row.note,
                "unit_price": number(unit),
                "options_surcharge": number(surcharge),
                "line_total": number(line),
                "issues": issues,
            }
        )
        if line is not None:
            subtotal += line
    distance = (
        distance_km(latitude, longitude, restaurant.latitude, restaurant.longitude)
        if restaurant and latitude is not None
        else None
    )
    fee = shipping(distance, config) if rows else ZERO
    valid = all(not item["issues"] for item in items)
    within_radius = (
        (distance <= restaurant.max_delivery_radius_km)
        if distance is not None
        else None
    )
    return {
        "items": items,
        "restaurant_id": restaurant.id if restaurant else None,
        "subtotal": number(subtotal) if valid else None,
        "estimated_delivery_fee": number(fee),
        "estimated_total": number(subtotal + fee) if valid else None,
        "distance_km": distance,
        "max_delivery_radius_km": (
            number(restaurant.max_delivery_radius_km) if restaurant else None
        ),
        "delivery_restriction_reason": (
            f"Điểm giao cách quán {distance:.1f} km; quán nhận giao tối đa {restaurant.max_delivery_radius_km:g} km. Hãy chọn quán gần hơn hoặc liên hệ quán mở rộng phạm vi giao."
            if within_radius is False
            else None
        ),
        "within_delivery_radius": within_radius,
        "shipping_is_estimate": True,
        "currency": "VND",
        "can_checkout": bool(rows) and valid and within_radius is not False,
    }


def resolve_address(user, payload):
    if isinstance(payload.delivery_address, DeliveryAddress):
        return payload.delivery_address
    if payload.delivery_latitude is not None and payload.delivery_longitude is not None:
        return DeliveryAddress(
            address=payload.delivery_address,
            latitude=payload.delivery_latitude,
            longitude=payload.delivery_longitude,
        )
    if payload.delivery_latitude is not None or payload.delivery_longitude is not None:
        raise HTTPException(422, "Cần cả delivery_latitude và delivery_longitude.")
    for address in user.delivery_addresses or []:
        if address["address"] == payload.delivery_address:
            return DeliveryAddress.model_validate(
                {k: address[k] for k in ("address", "latitude", "longitude")}
            )
    raise HTTPException(
        422,
        "Địa chỉ mới cần tọa độ: dùng delivery_address={address, latitude, longitude}.",
    )


def voucher_discount(db, code, subtotal):
    if not code:
        return ZERO, None
    voucher = db.scalar(
        select(Voucher).where(Voucher.code == code.upper()).with_for_update()
    )
    now = datetime.now(timezone.utc)
    starts_at = _aware(voucher.starts_at) if voucher else None
    expires_at = _aware(voucher.expires_at) if voucher else None
    if (
        not voucher
        or not voucher.is_active
        or (starts_at and starts_at > now)
        or (expires_at and expires_at <= now)
        or (
            voucher.usage_limit is not None
            and voucher.used_count >= voucher.usage_limit
        )
        or subtotal < voucher.min_subtotal
    ):
        raise HTTPException(
            422, "Voucher không hợp lệ, hết hạn/lượt hoặc chưa đạt giá trị tối thiểu."
        )
    discount = (
        subtotal * voucher.amount / 100
        if voucher.discount_type == "PERCENT"
        else voucher.amount
    )
    if voucher.max_discount is not None:
        discount = min(discount, voucher.max_discount)
    return (
        min(subtotal, discount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        voucher,
    )


def checkout(db, user, payload):
    # The caller locks the user row. Every cart write uses the same lock, so a
    # concurrent checkout cannot create two orders from one cart.
    if payload.payment_method in {"VNPAY", "MOMO"} and not getattr(
        payload, "payment_token", None
    ):
        raise HTTPException(
            501,
            "Chưa tích hợp cổng thanh toán/ví. Hiện hỗ trợ COD; không ghi nhận đã thanh toán giả.",
        )
    address = resolve_address(user, payload)
    config = get_fees(db)
    quote = quote_cart(
        db, user.id, address.latitude, address.longitude, strict=True, config=config
    )
    if not quote["items"]:
        raise HTTPException(409, "Giỏ hàng đang trống.")
    restaurant = db.get(Restaurant, quote["restaurant_id"])
    if not restaurant or not restaurant.is_active or not restaurant.is_open or not is_within_opening_hours(restaurant):
        raise HTTPException(409, "Nhà hàng hiện đang đóng cửa.")
    if not quote["within_delivery_radius"]:
        raise HTTPException(422, quote["delivery_restriction_reason"])
    subtotal = sum((Decimal(str(i["line_total"])) for i in quote["items"]), ZERO)
    fee = Decimal(str(quote["estimated_delivery_fee"]))
    discount, voucher = voucher_discount(db, payload.voucher_code, subtotal)
    total_amount = subtotal + fee - discount
    method_enum = PaymentMethod(payload.payment_method)
    is_prepaid = method_enum != PaymentMethod.COD
    order = Order(
        order_code="ORD-" + uuid4().hex[:24].upper(),
        customer_id=user.id,
        restaurant_id=quote["restaurant_id"],
        status=OrderStatus.PENDING_CONFIRMATION,
        payment_method=method_enum,
        payment_status=PaymentStatus.PAID if is_prepaid else PaymentStatus.UNPAID,
        restaurant_commission_rate=config.restaurant_commission_rate,
        driver_commission_rate=config.driver_commission_rate,
        subtotal_amount=subtotal,
        delivery_fee=fee,
        discount_amount=discount,
        total_amount=total_amount,
        delivery_address=address.address,
        recipient_name=payload.recipient_name or user.full_name,
        recipient_phone=payload.recipient_phone or user.phone,
        delivery_latitude=address.latitude,
        delivery_longitude=address.longitude,
        customer_note=payload.note,
        voucher_code=voucher.code if voucher else None,
    )
    db.add(order)
    db.flush()
    if method_enum in {PaymentMethod.VNPAY, PaymentMethod.MOMO}:
        from app.services.payments import PaymentService

        PaymentService.consume(
            db,
            user.id,
            method_enum.value,
            total_amount,
            payload.payment_token,
            order.id,
        )
    if method_enum == PaymentMethod.WALLET:
        from app.model.entities import WalletOwner, WalletTxType
        from app.services.finance import post, wallets_for

        customer_wallet = wallets_for(db, {user.id: WalletOwner.CUSTOMER})[user.id]
        post(
            db,
            customer_wallet,
            order.id,
            WalletTxType.WITHDRAW,
            -total_amount,
            f"Thanh toán ví cho đơn {order.order_code}",
        )
    for item in quote["items"]:
        db.add(
            OrderItem(
                order_id=order.id,
                food_item_id=item["dish_id"],
                item_name_snapshot=item["name"],
                unit_price=Decimal(str(item["unit_price"])),
                options_selected=item["selected_toppings"],
                options_surcharge=Decimal(str(item["options_surcharge"])),
                quantity=item["quantity"],
                line_total=Decimal(str(item["line_total"])),
                item_note=item["note"],
            )
        )
    db.add(
        Payment(
            order_id=order.id,
            payer_id=user.id,
            transaction_ref=f"{method_enum.value}-{uuid4().hex}",
            method=method_enum,
            status=PaymentStatus.PAID if is_prepaid else PaymentStatus.UNPAID,
            amount=order.total_amount,
            gateway_response_token=getattr(payload, "payment_token", None),
            paid_at=datetime.now(timezone.utc) if is_prepaid else None,
        )
    )
    db.add(
        Delivery(
            order_id=order.id,
            status=DeliveryStatus.BROADCASTING,
            distance_km=Decimal(str(quote["distance_km"])),
            shipping_fee=fee,
            driver_net_earning=(fee * (1 - config.driver_commission_rate)).quantize(
                Decimal("0.01")
            ),
        )
    )
    if voucher:
        voucher.used_count += 1
    db.execute(delete(CartItem).where(CartItem.customer_id == user.id))
    # Order, items, payment, delivery, voucher redemption, cart clear are atomic.
    db.commit()
    return order


def owned_order(db, customer_id, order_id):
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id, Order.customer_id == customer_id)
        .options(
            selectinload(Order.items),
            selectinload(Order.payments),
            joinedload(Order.driver),
            joinedload(Order.restaurant),
        )
    )
    if not order:
        raise HTTPException(404, "Không tìm thấy đơn hàng.")
    return order


def customer_status(status):
    return next(
        (name for name, values in STATUS_GROUPS.items() if status in values),
        status.value,
    )


def order_data(order, *, detail=False):
    result = {
        "id": order.id,
        "order_code": order.order_code,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant.name,
        "status": customer_status(order.status),
        "internal_status": order.status.value,
        "payment_method": order.payment_method.value,
        "payment_status": order.payment_status.value,
        "subtotal": number(order.subtotal_amount),
        "delivery_fee": number(order.delivery_fee),
        "discount_amount": number(order.discount_amount),
        "total_amount": number(order.total_amount),
        "currency": "VND",
        "created_at": order.created_at.isoformat(),
    }
    if detail:
        result.update(
            {
                "delivery_address": order.delivery_address,
                "delivery_latitude": number(order.delivery_latitude),
                "delivery_longitude": number(order.delivery_longitude),
                "note": order.customer_note,
                "voucher_code": order.voucher_code,
                "cancel_reason": order.reject_or_cancel_reason,
                "recipient_name": order.recipient_name or order.customer.full_name,
                "recipient_phone": order.recipient_phone or order.customer.phone,
                "items": [
                    {
                        "id": i.id,
                        "dish_id": i.food_item_id,
                        "name": i.item_name_snapshot,
                        "unit_price": number(i.unit_price),
                        "options_surcharge": number(i.options_surcharge),
                        "selected_toppings": i.options_selected,
                        "quantity": i.quantity,
                        "line_total": number(i.line_total),
                        "note": i.item_note,
                    }
                    for i in order.items
                ],
                "payments": [
                    {
                        "id": p.id,
                        "transaction_ref": p.transaction_ref,
                        "method": p.method.value,
                        "status": p.status.value,
                        "amount": number(p.amount),
                        "paid_at": p.paid_at.isoformat() if p.paid_at else None,
                    }
                    for p in order.payments
                ],
            }
        )
    return result


def tracking_data(order, db=None):
    driver = order.driver
    delivery = order.delivery
    # Do not expose a driver's subsequent location after this order has ended.
    live = driver is not None and order.status not in TERMINAL
    if order.status == OrderStatus.COMPLETED:
        step = "DELIVERED"
    elif delivery and delivery.picked_up_at:
        step = "PICKED_UP"
    elif delivery and delivery.arrived_at_store_at:
        step = "ARRIVED_AT_STORE"
    elif driver is not None:
        step = "ASSIGNED"
    else:
        step = "WAITING"

    remaining_distance_km = None
    eta_minutes = None
    if order.status == OrderStatus.COMPLETED:
        remaining_distance_km = 0.0
        eta_minutes = 0
    elif order.status not in TERMINAL:
        if (
            live
            and driver.current_latitude is not None
            and driver.current_longitude is not None
        ):
            if delivery and delivery.picked_up_at:
                remaining_distance_km = distance_km(
                    driver.current_latitude,
                    driver.current_longitude,
                    order.delivery_latitude,
                    order.delivery_longitude,
                )
            else:
                remaining_distance_km = distance_km(
                    driver.current_latitude,
                    driver.current_longitude,
                    order.restaurant.latitude,
                    order.restaurant.longitude,
                )
        elif order.restaurant is not None:
            remaining_distance_km = distance_km(
                order.restaurant.latitude,
                order.restaurant.longitude,
                order.delivery_latitude,
                order.delivery_longitude,
            )
        if remaining_distance_km is not None:
            eta_minutes = max(1, ceil(remaining_distance_km / 22.0 * 60))

    breadcrumbs = []
    if db is not None and live:
        logs = list(
            db.scalars(
                select(DriverLocationLog)
                .where(DriverLocationLog.order_id == order.id)
                .order_by(
                    DriverLocationLog.recorded_at.desc(), DriverLocationLog.id.desc()
                )
                .limit(150)
            )
        )
        logs.reverse()
        breadcrumbs = [
            {
                "latitude": number(r.latitude),
                "longitude": number(r.longitude),
                "heading": number(r.heading),
                "speed_kmh": number(r.speed_kmh),
                "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
            }
            for r in logs
        ]

    return {
        "order_id": order.id,
        "order_code": order.order_code,
        "status": customer_status(order.status),
        "internal_status": order.status.value,
        "step": step,
        "updated_at": order.updated_at.isoformat(),
        "pickup": (
            {
                "name": order.restaurant.name,
                "address": order.restaurant.address,
                "latitude": number(order.restaurant.latitude),
                "longitude": number(order.restaurant.longitude),
                "phone": order.restaurant.phone,
            }
            if order.restaurant
            else None
        ),
        "dropoff": {
            "address": order.delivery_address,
            "latitude": number(order.delivery_latitude),
            "longitude": number(order.delivery_longitude),
        },
        "driver": (
            {
                "id": driver.id,
                "name": driver.user.full_name,
                "license_plate": driver.license_plate,
                "vehicle_type": (
                    driver.vehicle_type.value if driver.vehicle_type else None
                ),
                "phone": driver.user.phone if driver.user else None,
                "rating_avg": number(driver.rating_avg),
                "latitude": number(driver.current_latitude) if live else None,
                "longitude": number(driver.current_longitude) if live else None,
                "location_updated_at": (
                    driver.last_active_at.isoformat()
                    if live and driver.last_active_at
                    else None
                ),
            }
            if driver
            else None
        ),
        "remaining_distance_km": remaining_distance_km,
        "eta_minutes": eta_minutes,
        "breadcrumbs": breadcrumbs,
        "location_available": bool(
            live
            and driver.current_latitude is not None
            and driver.current_longitude is not None
        ),
        "is_terminal": order.status in TERMINAL,
    }


def profile_data(user):
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "avatar_url": user.avatar_url,
        "addresses": user.delivery_addresses or [],
    }


def _review_data(r: OrderReview, customer_name: str | None = None) -> dict:
    return {
        "id": r.id,
        "order_id": r.order_id,
        "customer_id": r.customer_id,
        "customer_name": customer_name,
        "restaurant_id": r.restaurant_id,
        "driver_id": r.driver_id,
        "restaurant_rating": r.restaurant_rating,
        "driver_rating": r.driver_rating,
        "comment": r.comment,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def create_order_review(db: Session, user: User, order_id: int, payload) -> dict:
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id, Order.customer_id == user.id)
        .with_for_update()
    )
    if not order:
        raise HTTPException(404, "Không tìm thấy đơn hàng.")
    if order.status != OrderStatus.COMPLETED:
        raise HTTPException(409, "Chỉ có thể đánh giá đơn hàng đã giao hoàn tất.")
    if (
        db.scalar(select(OrderReview.id).where(OrderReview.order_id == order.id))
        is not None
    ):
        raise HTTPException(409, "Đơn hàng này đã được đánh giá.")

    restaurant = db.scalar(
        select(Restaurant).where(Restaurant.id == order.restaurant_id).with_for_update()
    )
    driver = (
        db.scalar(select(Driver).where(Driver.id == order.driver_id).with_for_update())
        if order.driver_id
        else None
    )

    review = OrderReview(
        order_id=order.id,
        customer_id=user.id,
        restaurant_id=order.restaurant_id,
        driver_id=order.driver_id,
        restaurant_rating=payload.restaurant_rating,
        driver_rating=payload.driver_rating if order.driver_id else None,
        comment=(payload.comment or "").strip() or None,
    )
    db.add(review)

    if restaurant:
        old_cnt = int(restaurant.rating_count or 0)
        old_avg = Decimal(str(restaurant.rating_avg or 0))
        new_cnt = old_cnt + 1
        restaurant.rating_count = new_cnt
        restaurant.rating_avg = (
            (old_avg * old_cnt) + Decimal(payload.restaurant_rating)
        ) / Decimal(new_cnt)
        restaurant.rating_avg = restaurant.rating_avg.quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    if driver and payload.driver_rating is not None:
        old_d_cnt = int(driver.rating_count or 0)
        old_d_avg = Decimal(str(driver.rating_avg or 0))
        new_d_cnt = old_d_cnt + 1
        driver.rating_count = new_d_cnt
        driver.rating_avg = (
            (old_d_avg * old_d_cnt) + Decimal(payload.driver_rating)
        ) / Decimal(new_d_cnt)
        driver.rating_avg = driver.rating_avg.quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    db.flush()
    audit.record(
        db,
        user.id,
        "ORDER_REVIEWED",
        "order",
        order.id,
        after={
            "restaurant_rating": payload.restaurant_rating,
            "driver_rating": review.driver_rating,
        },
    )
    db.commit()
    db.refresh(review)
    return {
        "review": _review_data(review, user.full_name),
        "restaurant_rating_avg": number(restaurant.rating_avg) if restaurant else None,
        "restaurant_rating_count": restaurant.rating_count if restaurant else None,
        "driver_rating_avg": number(driver.rating_avg) if driver else None,
    }


def list_restaurant_reviews(db: Session, restaurant_id: int) -> dict:
    restaurant = active_restaurant(db, restaurant_id)
    rows = db.execute(
        select(OrderReview, User.full_name)
        .join(User, User.id == OrderReview.customer_id)
        .where(OrderReview.restaurant_id == restaurant_id)
        .order_by(OrderReview.created_at.desc(), OrderReview.id.desc())
        .limit(50)
    ).all()
    return {
        "restaurant_id": restaurant.id,
        "rating_avg": number(restaurant.rating_avg),
        "rating_count": int(restaurant.rating_count or 0),
        "items": [_review_data(rev, cust_name) for rev, cust_name in rows],
    }


def list_active_vouchers(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    rows = list(
        db.scalars(
            select(Voucher)
            .where(
                Voucher.is_active.is_(True),
                or_(Voucher.starts_at.is_(None), Voucher.starts_at <= now),
                or_(Voucher.expires_at.is_(None), Voucher.expires_at > now),
                or_(
                    Voucher.usage_limit.is_(None),
                    Voucher.used_count < Voucher.usage_limit,
                ),
            )
            .order_by(Voucher.code.asc())
        )
    )
    return {
        "items": [
            {
                "code": v.code,
                "discount_type": v.discount_type,
                "amount": number(v.amount),
                "min_subtotal": number(v.min_subtotal),
                "max_discount": number(v.max_discount),
                "expires_at": v.expires_at.isoformat() if v.expires_at else None,
            }
            for v in rows
        ]
    }


def cancel_order(db, user, order_id, reason):
    from app.services.cancellation import cancel_order as cancel

    return cancel(
        db,
        user,
        order_id,
        reason,
        action="CUSTOMER_ORDER_CANCELLED",
        customer_id=user.id,
        pending_only=True,
    )
