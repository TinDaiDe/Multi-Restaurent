"""Merchant (Restaurant) service backed by PostgreSQL/PostGIS (APIs STT 22–32)."""

from datetime import date, datetime, time as dt_time
from decimal import Decimal
import re

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from app.model.customer import CartItem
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
    PaymentStatus,
    Restaurant,
    User,
    UserRole,
    UserStatus,
    Wallet,
    WalletOwner,
    WalletTxType,
    utcnow,
)
from app.model.operations import DriverOffer
from app.services import audit, gps_hub
from app.services.admin import ZONE
from app.services.customer import TERMINAL, number
from app.services.fees import get_fees, money
from app.services.finance import (
    has_unreleased_reserve,
    post,
    release_reserve,
    wallets_for,
)

ZERO = Decimal("0.00")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "danh-muc"


def parse_time(val: str) -> dt_time:
    try:
        parts = [int(x) for x in val.split(":")]
        if len(parts) not in (2, 3):
            raise ValueError("Invalid time parts")
        return dt_time(parts[0], parts[1], parts[2] if len(parts) > 2 else 0)
    except (ValueError, IndexError) as exc:
        raise HTTPException(
            422, f"Giờ không hợp lệ: '{val}' (định dạng HH:MM từ 00:00 đến 23:59)."
        ) from exc


def resolve_restaurant(
    db: Session, user: User | None, *, lock: bool = False
) -> Restaurant:
    if user is None or user.role != UserRole.RESTAURANT_MANAGER:
        raise HTTPException(403, "Chỉ chủ nhà hàng mới có quyền truy cập.")
    stmt = select(Restaurant).where(Restaurant.owner_id == user.id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    restaurant = db.scalar(stmt)
    if restaurant is None:
        raise HTTPException(404, "Không tìm thấy hồ sơ nhà hàng.")
    return restaurant


def extract_toppings(options_schema: dict | None) -> list[dict]:
    if not options_schema or not isinstance(options_schema, dict):
        return []
    result = []
    for group in options_schema.get("groups", []):
        for opt in group.get("options", []):
            title = opt.get("title") or opt.get("name")
            if title:
                result.append(
                    {
                        "name": title,
                        "price": number(opt.get("price", 0)),
                        "group": group.get("name", "Topping thêm"),
                    }
                )
    return result


def build_options_schema(
    toppings: list, existing_schema: dict | None = None
) -> dict | None:
    if not toppings:
        return existing_schema
    options = []
    for item in toppings:
        data = item.model_dump() if hasattr(item, "model_dump") else dict(item)
        title = data.get("name") or data.get("title")
        if title:
            options.append({"title": title, "price": float(data.get("price", 0))})
    if not options:
        return existing_schema
    groups = []
    if existing_schema and isinstance(existing_schema, dict):
        groups = [
            g
            for g in existing_schema.get("groups", [])
            if g.get("name") != "Topping thêm"
        ]
    groups.append({"name": "Topping thêm", "required": False, "options": options})
    return {"groups": groups}


def format_dish(dish: FoodItem, menu_name: str | None = None) -> dict:
    category_name = menu_name or (dish.menu.name if dish.menu else "Thực đơn")
    return {
        "id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "menu_id": dish.menu_id,
        "name": dish.name,
        "description": dish.description,
        "category": category_name,
        "price": number(
            dish.discount_price if dish.discount_price is not None else dish.base_price
        ),
        "base_price": number(dish.base_price),
        "discount_price": number(dish.discount_price),
        "image_url": dish.image_url,
        "toppings": extract_toppings(dish.options_schema),
        "options_schema": dish.options_schema or {"groups": []},
        "prep_time_minutes": dish.prep_time_minutes,
        "is_available": dish.is_available,
        "is_active": dish.is_active,
    }


def format_order(order: Order) -> dict:
    items = [
        {
            "id": i.id,
            "dish_id": i.food_item_id,
            "name": i.item_name_snapshot,
            "quantity": i.quantity,
            "unit_price": number(i.unit_price),
            "options_surcharge": number(i.options_surcharge),
            "selected_toppings": i.options_selected or [],
            "line_total": number(i.line_total),
            "note": i.item_note,
        }
        for i in order.items
    ]
    summary = ", ".join(f"{i.quantity}x {i.item_name_snapshot}" for i in order.items)
    return {
        "id": order.id,
        "order_id": order.id,
        "order_code": order.order_code,
        "customer_id": order.customer_id,
        "customer_name": order.customer.full_name if order.customer else None,
        "restaurant_id": order.restaurant_id,
        "driver_id": order.driver_id,
        "status": order.status.value,
        "payment_method": order.payment_method.value,
        "payment_status": order.payment_status.value,
        "subtotal_amount": number(order.subtotal_amount),
        "delivery_fee": number(order.delivery_fee),
        "discount_amount": number(order.discount_amount),
        "total_amount": number(order.total_amount),
        "items_summary": summary,
        "items": items,
        "note": order.customer_note,
        "reject_or_cancel_reason": order.reject_or_cancel_reason,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "confirmed_at": order.confirmed_at.isoformat() if order.confirmed_at else None,
        "prepared_at": order.prepared_at.isoformat() if order.prepared_at else None,
    }


def list_orders(
    db: Session,
    restaurant: Restaurant,
    status: str | None = None,
    from_date=None,
    to_date=None,
    page=1,
    page_size=20,
) -> dict:
    from app.services.admin import date_window

    filters = [Order.restaurant_id == restaurant.id]
    if status:
        try:
            if status.strip().upper() == "ACTIVE":
                filters.append(Order.status.not_in(TERMINAL))
            else:
                filters.append(Order.status == OrderStatus(status.strip().upper()))
        except ValueError as exc:
            raise HTTPException(422, "Trạng thái lọc không hợp lệ.") from exc
    if from_date or to_date:
        start = from_date or to_date
        end = to_date or from_date
        low, high = date_window(start, end)
        filters.extend([Order.created_at >= low, Order.created_at < high])
    total = db.scalar(select(func.count(Order.id)).where(*filters))
    orders = list(
        db.scalars(
            select(Order)
            .where(*filters)
            .options(selectinload(Order.items), joinedload(Order.customer))
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "ok": True,
        "total": total,
        "orders": [format_order(o) for o in orders],
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
    }


def find_locked_order(db: Session, restaurant: Restaurant, order_ref: str) -> Order:
    clean = str(order_ref).strip().lstrip("#")
    stmt = select(Order).where(Order.restaurant_id == restaurant.id)
    if clean.isdigit():
        stmt = stmt.where((Order.id == int(clean)) | (Order.order_code == clean))
    else:
        stmt = stmt.where(Order.order_code == clean)
    order = db.scalar(stmt.with_for_update().execution_options(populate_existing=True))
    if order is None:
        raise HTTPException(404, f"Không tìm thấy đơn hàng '{order_ref}' của nhà hàng.")
    return order


def ensure_broadcast_delivery(db: Session, order: Order) -> Delivery:
    delivery = db.scalar(
        select(Delivery).where(Delivery.order_id == order.id).with_for_update()
    )
    if delivery is None:
        config = get_fees(db)
        fee = order.delivery_fee or Decimal("15000.00")
        net = money(
            fee * (1 - (order.driver_commission_rate or config.driver_commission_rate))
        )
        delivery = Delivery(
            order_id=order.id,
            status=DeliveryStatus.BROADCASTING,
            distance_km=Decimal("1.50"),
            shipping_fee=fee,
            driver_net_earning=net,
        )
        db.add(delivery)
        db.flush()
    return delivery


def transition_order(
    db: Session,
    restaurant: Restaurant,
    actor_id: int,
    order_ref: str,
    target_raw: str,
    reason: str | None = None,
) -> dict:
    status_map = {
        "ACCEPTED": OrderStatus.PREPARING,
        "CONFIRMED": OrderStatus.CONFIRMED,
        "PREPARING": OrderStatus.PREPARING,
        "READY": OrderStatus.READY_FOR_PICKUP,
        "READY_FOR_PICKUP": OrderStatus.READY_FOR_PICKUP,
        "WAITING_FOR_DRIVER": OrderStatus.WAITING_FOR_DRIVER,
        "REJECTED": OrderStatus.REJECTED,
        "CANCELLED": OrderStatus.CANCELLED,
    }
    clean_status = target_raw.strip().upper()
    target = status_map.get(clean_status)
    if target is None:
        raise HTTPException(400, f"Trạng thái đích '{target_raw}' không hợp lệ.")

    order = find_locked_order(db, restaurant, order_ref)
    before_status = order.status

    if order.status == target:
        return {
            "ok": True,
            "idempotent": True,
            "order_id": order.id,
            "order_code": order.order_code,
            "status": order.status.value,
            "reason": order.reject_or_cancel_reason,
            "updated_at": (order.updated_at or utcnow()).isoformat(),
        }

    if target in {OrderStatus.CONFIRMED, OrderStatus.PREPARING}:
        if order.status not in {
            OrderStatus.PENDING_CONFIRMATION,
            OrderStatus.CONFIRMED,
        }:
            raise HTTPException(
                400,
                f"Không thể chuyển đơn từ {order.status.value} sang {target.value}.",
            )
        order.status = target
        order.confirmed_at = order.confirmed_at or utcnow()
        ensure_broadcast_delivery(db, order)
        audit.record(
            db,
            actor_id,
            "MERCHANT_ORDER_ACCEPTED",
            "order",
            order.id,
            before={"status": before_status.value},
            after={"status": order.status.value},
        )
    elif target in {OrderStatus.READY_FOR_PICKUP, OrderStatus.WAITING_FOR_DRIVER}:
        if order.status not in {
            OrderStatus.PENDING_CONFIRMATION,
            OrderStatus.CONFIRMED,
            OrderStatus.PREPARING,
            OrderStatus.READY_FOR_PICKUP,
        }:
            raise HTTPException(
                400,
                f"Không thể báo hoàn tất chế biến khi đơn đang ở {order.status.value}.",
            )
        order.confirmed_at = order.confirmed_at or utcnow()
        order.prepared_at = utcnow()
        order.status = target
        ensure_broadcast_delivery(db, order)
        audit.record(
            db,
            actor_id,
            "MERCHANT_ORDER_READY",
            "order",
            order.id,
            before={"status": before_status.value},
            after={"status": order.status.value},
        )
    elif target in {OrderStatus.REJECTED, OrderStatus.CANCELLED}:
        if not reason or not reason.strip():
            raise HTTPException(400, "Cần cung cấp lý do từ chối hoặc hủy đơn hàng.")
        if order.delivery and order.delivery.arrived_at_store_at is not None:
            raise HTTPException(
                409,
                "Tài xế đã đến quán, không thể tự hủy đơn. Vui lòng liên hệ hỗ trợ.",
            )
        if order.status not in {
            OrderStatus.PENDING_CONFIRMATION,
            OrderStatus.CONFIRMED,
            OrderStatus.PREPARING,
        }:
            raise HTTPException(
                400,
                f"Không thể từ chối đơn khi đang ở trạng thái {order.status.value}.",
            )

        from app.services.cancellation import cancel_order

        cancel_order(
            db,
            db.get(User, actor_id),
            order.id,
            reason.strip(),
            target=target,
            action="MERCHANT_ORDER_REJECTED",
        )
        return {
            "ok": True,
            "idempotent": False,
            "order_id": order.id,
            "order_code": order.order_code,
            "status": order.status.value,
            "reason": order.reject_or_cancel_reason,
            "updated_at": (order.updated_at or utcnow()).isoformat(),
        }

    db.commit()
    gps_hub.notify_order(order.id)
    return {
        "ok": True,
        "idempotent": False,
        "order_id": order.id,
        "order_code": order.order_code,
        "status": order.status.value,
        "reason": order.reject_or_cancel_reason,
        "updated_at": (order.updated_at or utcnow()).isoformat(),
    }


def list_categories(db: Session, restaurant: Restaurant) -> dict:
    rows = db.execute(
        select(Menu, func.count(FoodItem.id).filter(FoodItem.is_active.is_(True)))
        .outerjoin(FoodItem, FoodItem.menu_id == Menu.id)
        .where(Menu.restaurant_id == restaurant.id, Menu.is_active.is_(True))
        .group_by(Menu.id)
        .order_by(Menu.display_order, Menu.id)
    ).all()
    categories = [
        {
            "id": menu.id,
            "name": menu.name,
            "slug": slugify(menu.name),
            "description": menu.description,
            "display_order": menu.display_order,
            "dish_count": int(count or 0),
        }
        for menu, count in rows
    ]
    return {"ok": True, "total": len(categories), "categories": categories}


def create_category(db: Session, restaurant: Restaurant, payload) -> dict:
    db.scalar(
        select(Restaurant.id).where(Restaurant.id == restaurant.id).with_for_update()
    )
    name = payload.name.strip()
    existing = db.scalar(
        select(Menu).where(
            Menu.restaurant_id == restaurant.id,
            func.lower(Menu.name) == name.lower(),
            Menu.is_active.is_(True),
        )
    )
    if existing:
        raise HTTPException(409, "Danh mục món này đã tồn tại trong thực đơn quán.")
    max_order = db.scalar(
        select(func.coalesce(func.max(Menu.display_order), 0)).where(
            Menu.restaurant_id == restaurant.id
        )
    )
    menu = Menu(
        restaurant_id=restaurant.id,
        name=name,
        description=payload.description,
        display_order=payload.display_order or (int(max_order or 0) + 1),
        is_active=True,
    )
    db.add(menu)
    db.commit()
    db.refresh(menu)
    return {
        "ok": True,
        "category": {
            "id": menu.id,
            "name": menu.name,
            "slug": payload.slug or slugify(menu.name),
            "description": menu.description,
            "display_order": menu.display_order,
            "dish_count": 0,
        },
    }


def resolve_menu_for_dish(
    db: Session, restaurant: Restaurant, menu_id: int | None, category_name: str | None
) -> Menu:
    if menu_id is not None:
        menu = db.scalar(
            select(Menu).where(
                Menu.id == menu_id,
                Menu.restaurant_id == restaurant.id,
                Menu.is_active.is_(True),
            )
        )
        if menu is None:
            raise HTTPException(404, "Không tìm thấy danh mục menu_id thuộc nhà hàng.")
        return menu
    if category_name:
        clean = category_name.strip()
        menu = db.scalar(
            select(Menu).where(
                Menu.restaurant_id == restaurant.id,
                func.lower(Menu.name) == clean.lower(),
                Menu.is_active.is_(True),
            )
        )
        if menu is not None:
            return menu
        max_order = db.scalar(
            select(func.coalesce(func.max(Menu.display_order), 0)).where(
                Menu.restaurant_id == restaurant.id
            )
        )
        menu = Menu(
            restaurant_id=restaurant.id,
            name=clean,
            display_order=int(max_order or 0) + 1,
            is_active=True,
        )
        db.add(menu)
        db.flush()
        return menu
    menu = db.scalar(
        select(Menu)
        .where(Menu.restaurant_id == restaurant.id, Menu.is_active.is_(True))
        .order_by(Menu.display_order, Menu.id)
        .limit(1)
    )
    if menu is None:
        menu = Menu(
            restaurant_id=restaurant.id,
            name="Thực đơn chính",
            display_order=1,
            is_active=True,
        )
        db.add(menu)
        db.flush()
    return menu


def list_dishes(
    db: Session, restaurant: Restaurant, category: str | None = None
) -> dict:
    stmt = (
        select(FoodItem)
        .join(Menu, Menu.id == FoodItem.menu_id)
        .where(
            FoodItem.restaurant_id == restaurant.id,
            FoodItem.is_active.is_(True),
            Menu.is_active.is_(True),
        )
        .options(joinedload(FoodItem.menu))
        .order_by(FoodItem.id)
    )
    if category:
        clean = category.strip().lower()
        stmt = stmt.where(func.lower(Menu.name).contains(clean, autoescape=True))
    dishes = [format_dish(d) for d in db.scalars(stmt)]
    return {"ok": True, "total": len(dishes), "dishes": dishes}


def create_dish(db: Session, restaurant: Restaurant, actor_id: int, payload) -> dict:
    db.scalar(
        select(Restaurant.id).where(Restaurant.id == restaurant.id).with_for_update()
    )
    menu = resolve_menu_for_dish(db, restaurant, payload.menu_id, payload.category)
    schema = payload.options_schema or build_options_schema(payload.toppings)
    dish = FoodItem(
        restaurant_id=restaurant.id,
        menu_id=menu.id,
        name=payload.name.strip(),
        description=payload.description,
        base_price=payload.price,
        discount_price=payload.discount_price,
        image_url=payload.image_url
        or "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=600&q=80",
        is_available=payload.is_available,
        is_active=True,
        prep_time_minutes=payload.prep_time_minutes,
        options_schema=schema,
    )
    db.add(dish)
    db.flush()
    audit.record(
        db,
        actor_id,
        "MERCHANT_DISH_CREATED",
        "food_item",
        dish.id,
        after={"name": dish.name, "price": number(dish.base_price)},
    )
    db.commit()
    db.refresh(dish)
    return {"ok": True, "dish": format_dish(dish, menu.name)}


def get_owned_dish(
    db: Session, restaurant: Restaurant, dish_id: int, *, lock: bool = False
) -> FoodItem:
    stmt = select(FoodItem).where(
        FoodItem.id == dish_id,
        FoodItem.restaurant_id == restaurant.id,
        FoodItem.is_active.is_(True),
    )
    if lock:
        # PostgreSQL không cho phép FOR UPDATE đi kèm LEFT OUTER JOIN (joinedload)
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    else:
        stmt = stmt.options(joinedload(FoodItem.menu))
    dish = db.scalar(stmt)
    if dish is None:
        raise HTTPException(404, f"Không tìm thấy món ăn ID={dish_id}.")
    return dish


def update_dish(
    db: Session, restaurant: Restaurant, actor_id: int, dish_id: int, payload
) -> dict:
    db.scalar(
        select(Restaurant.id).where(Restaurant.id == restaurant.id).with_for_update()
    )
    dish = get_owned_dish(db, restaurant, dish_id, lock=True)
    if payload.menu_id is not None or payload.category is not None:
        menu = resolve_menu_for_dish(db, restaurant, payload.menu_id, payload.category)
        dish.menu_id = menu.id
    if payload.name is not None:
        dish.name = payload.name.strip()
    if payload.description is not None:
        dish.description = payload.description
    if payload.price is not None:
        dish.base_price = payload.price
        if dish.discount_price is not None and dish.discount_price > payload.price:
            dish.discount_price = payload.price
    if "discount_price" in payload.model_fields_set:
        dish.discount_price = payload.discount_price
    if dish.discount_price is not None and dish.discount_price > dish.base_price:
        raise HTTPException(422, "Giá khuyến mãi phải nhỏ hơn hoặc bằng giá gốc.")
    if payload.image_url is not None:
        dish.image_url = payload.image_url
    if payload.options_schema is not None:
        dish.options_schema = payload.options_schema
    elif payload.toppings is not None:
        dish.options_schema = build_options_schema(
            payload.toppings, dish.options_schema
        )
    if payload.prep_time_minutes is not None:
        dish.prep_time_minutes = payload.prep_time_minutes
    if payload.is_available is not None:
        dish.is_available = payload.is_available
    audit.record(
        db,
        actor_id,
        "MERCHANT_DISH_UPDATED",
        "food_item",
        dish.id,
        after={"name": dish.name, "is_available": dish.is_available},
    )
    db.commit()
    db.refresh(dish)
    return {"ok": True, "dish": format_dish(dish)}


def set_dish_availability(
    db: Session, restaurant: Restaurant, actor_id: int, dish_id: int, is_available: bool
) -> dict:
    db.scalar(
        select(Restaurant.id).where(Restaurant.id == restaurant.id).with_for_update()
    )
    dish = get_owned_dish(db, restaurant, dish_id, lock=True)
    before = dish.is_available
    dish.is_available = is_available
    audit.record(
        db,
        actor_id,
        "MERCHANT_DISH_AVAILABILITY_CHANGED",
        "food_item",
        dish.id,
        before={"is_available": before},
        after={"is_available": is_available},
    )
    db.commit()
    return {
        "ok": True,
        "item_id": dish.id,
        "dish_id": dish.id,
        "is_available": dish.is_available,
        "updated_at": (dish.updated_at or utcnow()).isoformat(),
    }


def delete_dish(
    db: Session, restaurant: Restaurant, actor_id: int, dish_id: int
) -> dict:
    db.scalar(
        select(Restaurant.id).where(Restaurant.id == restaurant.id).with_for_update()
    )
    dish = get_owned_dish(db, restaurant, dish_id, lock=True)
    snapshot = format_dish(dish)
    dish.is_active = False
    dish.is_available = False
    db.execute(delete(CartItem).where(CartItem.dish_id == dish.id))
    audit.record(
        db,
        actor_id,
        "MERCHANT_DISH_DELETED",
        "food_item",
        dish.id,
        before={"name": dish.name},
    )
    db.commit()
    return {"ok": True, "deleted_id": dish_id, "dish": snapshot}


def format_profile(restaurant: Restaurant) -> dict:
    return {
        "restaurant_id": restaurant.id,
        "owner_id": restaurant.owner_id,
        "name": restaurant.name,
        "slug": restaurant.slug,
        "phone": restaurant.phone,
        "address": restaurant.address,
        "latitude": number(restaurant.latitude),
        "longitude": number(restaurant.longitude),
        "open_time": restaurant.opening_time.strftime("%H:%M"),
        "close_time": restaurant.closing_time.strftime("%H:%M"),
        "opening_time": restaurant.opening_time.isoformat(),
        "closing_time": restaurant.closing_time.isoformat(),
        "is_accepting_orders": restaurant.is_open,
        "is_open": restaurant.is_open,
        "is_active": restaurant.is_active,
        "prep_time_minutes": restaurant.prep_time_minutes,
        "max_delivery_radius_km": restaurant.max_delivery_radius_km,
        "rating_avg": number(restaurant.rating_avg),
        "rating_count": restaurant.rating_count,
        "avatar_url": restaurant.avatar_url,
        "banner_url": restaurant.banner_url,
    }


def update_profile(db: Session, restaurant: Restaurant, actor_id: int, payload) -> dict:
    if payload.name is not None:
        restaurant.name = payload.name.strip()
    if payload.phone is not None:
        restaurant.phone = payload.phone.strip()
    if payload.address is not None:
        restaurant.address = payload.address.strip()
    if payload.latitude is not None:
        restaurant.latitude = Decimal(str(payload.latitude))
    if payload.longitude is not None:
        restaurant.longitude = Decimal(str(payload.longitude))
    open_str = payload.open_time or payload.opening_time
    close_str = payload.close_time or payload.closing_time
    if open_str is not None:
        restaurant.opening_time = parse_time(open_str)
    if close_str is not None:
        restaurant.closing_time = parse_time(close_str)
    accepting = (
        payload.is_accepting_orders
        if payload.is_accepting_orders is not None
        else payload.is_open
    )
    if accepting is not None:
        restaurant.is_open = accepting
    if payload.prep_time_minutes is not None:
        restaurant.prep_time_minutes = payload.prep_time_minutes
    if payload.max_delivery_radius_km is not None:
        restaurant.max_delivery_radius_km = payload.max_delivery_radius_km
    if payload.avatar_url is not None:
        restaurant.avatar_url = payload.avatar_url
    if payload.banner_url is not None:
        restaurant.banner_url = payload.banner_url
    audit.record(db, actor_id, "MERCHANT_PROFILE_UPDATED", "restaurant", restaurant.id)
    db.commit()
    db.refresh(restaurant)
    return {"ok": True, "profile": format_profile(restaurant)}


def classify_shift(dt_obj: datetime | None) -> str:
    if dt_obj is None:
        return "morning"
    local_dt = dt_obj.astimezone(ZONE)
    if local_dt.hour < 14:
        return "morning"
    if local_dt.hour < 18:
        return "afternoon"
    return "evening"


def analytics_revenue(
    db: Session,
    restaurant: Restaurant,
    date_filter: str = "all",
    shift: str = "all",
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict:
    stmt = (
        select(Order)
        .where(
            Order.restaurant_id == restaurant.id, Order.status == OrderStatus.COMPLETED
        )
        .options(
            selectinload(Order.items), joinedload(Order.driver).joinedload(Driver.user)
        )
        .order_by(
            Order.delivered_at.desc().nullslast(),
            Order.created_at.desc(),
            Order.id.desc(),
        )
    )
    orders = list(db.scalars(stmt))

    rows = []
    gross_total = ZERO
    commission_total = ZERO
    net_total = ZERO

    for o in orders:
        ts = o.delivered_at or o.created_at
        local_dt = ts.astimezone(ZONE) if ts else datetime.now(ZONE)
        row_date = local_dt.strftime("%Y-%m-%d")
        row_shift = classify_shift(ts)

        if date_filter and date_filter != "all" and row_date != date_filter:
            continue
        if from_date and local_dt.date() < from_date:
            continue
        if to_date and local_dt.date() > to_date:
            continue
        if shift and shift != "all" and row_shift != shift:
            continue

        sub = o.subtotal_amount or ZERO
        rate = (
            o.restaurant_commission_rate
            if o.restaurant_commission_rate is not None
            else Decimal("0.1500")
        )
        net = money(sub * (1 - rate))
        comm = money(sub - net)

        gross_total += sub
        commission_total += comm
        net_total += net

        items_str = ", ".join(f"{i.quantity}x {i.item_name_snapshot}" for i in o.items)
        driver_name = (
            o.driver.user.full_name
            if (o.driver and o.driver.user)
            else "Tài xế đối tác"
        )
        rows.append(
            {
                "order_id": o.id,
                "order_code": f"#{o.order_code.lstrip('#')}",
                "time": local_dt.strftime("%H:%M • %d/%m/%Y"),
                "date": row_date,
                "shift": row_shift,
                "items": items_str,
                "driver": driver_name,
                "subtotal": number(sub),
                "commission": number(comm),
                "net_payout": number(net),
                "status": "DELIVERED",
            }
        )

    wallet = db.scalar(select(Wallet).where(Wallet.user_id == restaurant.owner_id))
    return {
        "ok": True,
        "restaurant_id": restaurant.id,
        "orders_count": len(rows),
        "gross_revenue": number(gross_total),
        "platform_commission": number(commission_total),
        "net_payout": number(net_total),
        "wallet_balance": number(wallet.balance) if wallet else 0,
        "currency": "VND",
        "orders": rows,
    }


def update_category(db, restaurant, actor_id, category_id, payload=None):
    db.scalar(
        select(Restaurant.id).where(Restaurant.id == restaurant.id).with_for_update()
    )
    menu = db.scalar(
        select(Menu)
        .where(
            Menu.id == category_id,
            Menu.restaurant_id == restaurant.id,
            Menu.is_active.is_(True),
        )
        .with_for_update()
    )
    if not menu:
        raise HTTPException(404, "Không tìm thấy danh mục của quán.")
    before = {"name": menu.name, "is_active": menu.is_active}
    if payload is None:
        if db.scalar(
            select(FoodItem.id)
            .where(FoodItem.menu_id == menu.id, FoodItem.is_active.is_(True))
            .limit(1)
        ):
            raise HTTPException(
                409, "Danh mục còn món đang hoạt động; hãy chuyển hoặc xóa món trước."
            )
        menu.is_active = False
    else:
        duplicate = db.scalar(
            select(Menu.id).where(
                Menu.restaurant_id == restaurant.id,
                Menu.id != menu.id,
                Menu.is_active.is_(True),
                func.lower(Menu.name) == payload.name.lower(),
            )
        )
        if duplicate:
            raise HTTPException(409, "Tên danh mục đã tồn tại.")
        menu.name, menu.description, menu.display_order = (
            payload.name,
            payload.description,
            payload.display_order,
        )
    audit.record(
        db,
        actor_id,
        "MERCHANT_CATEGORY_UPDATED" if payload else "MERCHANT_CATEGORY_DELETED",
        "menu",
        menu.id,
        before=before,
        after={"name": menu.name, "is_active": menu.is_active},
    )
    db.commit()
    return {"ok": True, "category_id": menu.id}
