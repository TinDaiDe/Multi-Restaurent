"""Driver dispatch, PostGIS ST_DWithin scanning, GPS telemetry logs & delivery state machine."""

from datetime import timedelta, timezone
from decimal import Decimal
from math import atan2, ceil, cos, degrees, radians, sin

from fastapi import HTTPException
from geoalchemy2 import Geography
from sqlalchemy import and_, cast, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.model.entities import (
    Delivery,
    DeliveryStatus,
    Driver,
    Order,
    OrderStatus,
    Payment,
    PaymentMethod,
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
from app.model.operations import DriverLocationLog, DriverOffer, SystemConfig
from app.services import audit, gps_hub
from app.services.auth import require_role
from app.services.customer import TERMINAL, customer_status, distance_km, number
from app.services.fees import money
from app.services.finance import cod_reserve, post, release_reserve, wallets_for

OFFER_SECONDS = 30
DISPATCHABLE = (
    OrderStatus.CONFIRMED,
    OrderStatus.PREPARING,
    OrderStatus.READY_FOR_PICKUP,
    OrderStatus.WAITING_FOR_DRIVER,
)
PRIMARY_DISPATCH_RADIUS_KM = 3.0
FALLBACK_DISPATCH_RADIUS_KM = 5.0
DISPATCH_RADIUS_KM = FALLBACK_DISPATCH_RADIUS_KM
MAX_DISPATCH_RETRY_COUNT = 3
GPS_INTERVAL_SECONDS = 10
GPS_MAX_AGE_SECONDS = 120
GEOFENCE_RADIUS_METERS = 250
MAX_PLAUSIBLE_SPEED_KMH = 150.0
ZERO = Decimal("0.00")


def _parse_float(raw: str | None, default: float) -> float:
    try:
        return float(raw) if raw is not None else default
    except (TypeError, ValueError):
        return default


def _parse_int(raw: str | None, default: int) -> int:
    try:
        return int(float(raw)) if raw is not None else default
    except (TypeError, ValueError):
        return default


def get_dispatch_config(db) -> dict:
    """Read spatial dispatch & GPS constants from system_configs with safe defaults."""
    raw_map: dict[str, str] = {}
    try:
        rows = db.scalars(select(SystemConfig)).all()
        raw_map = {row.key: row.value for row in rows}
    except Exception:
        pass
    return {
        "max_dispatch_radius_km": _parse_float(
            raw_map.get("MAX_DISPATCH_RADIUS_KM"), PRIMARY_DISPATCH_RADIUS_KM
        ),
        "fallback_dispatch_radius_km": _parse_float(
            raw_map.get("FALLBACK_DISPATCH_RADIUS_KM"), FALLBACK_DISPATCH_RADIUS_KM
        ),
        "driver_offer_timeout_sec": _parse_int(
            raw_map.get("DRIVER_OFFER_TIMEOUT_SEC"), OFFER_SECONDS
        ),
        "max_dispatch_retry_count": _parse_int(
            raw_map.get("MAX_DISPATCH_RETRY_COUNT"), MAX_DISPATCH_RETRY_COUNT
        ),
        "driver_gps_interval_sec": _parse_int(
            raw_map.get("DRIVER_GPS_INTERVAL_SEC"), GPS_INTERVAL_SECONDS
        ),
        "geofence_arrival_radius_m": _parse_float(
            raw_map.get("GEOFENCE_ARRIVAL_RADIUS_M"), GEOFENCE_RADIUS_METERS
        ),
        "max_plausible_speed_kmh": _parse_float(
            raw_map.get("MAX_PLAUSIBLE_SPEED_KMH"), MAX_PLAUSIBLE_SPEED_KMH
        ),
    }


def compute_bearing_deg(lat1, lon1, lat2, lon2) -> float:
    """Compute initial compass bearing (0..360 deg) between two WGS84 coordinates."""
    phi1, phi2 = radians(float(lat1)), radians(float(lat2))
    dlon = radians(float(lon2) - float(lon1))
    y = sin(dlon) * cos(phi2)
    x = cos(phi1) * sin(phi2) - sin(phi1) * cos(phi2) * cos(dlon)
    return round((degrees(atan2(y, x)) + 360.0) % 360.0, 2)


def _is_postgres(db) -> bool:
    return bool(
        db is not None and db.bind is not None and db.bind.dialect.name == "postgresql"
    )


def _spatial_within_and_distance(db, col_a, col_b, radius_km: float):
    """Use PostGIS ST_DWithin(geography) on PostgreSQL (GiST index) and ST_DistanceSphere on SQLite tests."""
    if _is_postgres(db):
        geog_a = cast(col_a, Geography)
        geog_b = cast(col_b, Geography)
        within_expr = func.ST_DWithin(geog_a, geog_b, float(radius_km) * 1000.0)
        dist_km_expr = func.ST_Distance(geog_a, geog_b) / 1000.0
        return within_expr, dist_km_expr
    dist_km_expr = func.ST_DistanceSphere(col_a, col_b) / 1000.0
    return dist_km_expr <= float(radius_km), dist_km_expr


def profile(db, user_id, *, lock=False):
    require_role(db, user_id, UserRole.DRIVER, lock=lock)
    stmt = select(Driver).where(Driver.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    driver = db.scalar(stmt)
    if not driver:
        raise HTTPException(404, "Chưa có hồ sơ tài xế.")
    return driver


ACTIVE_DELIVERIES = (
    DeliveryStatus.ASSIGNED,
    DeliveryStatus.PICKED_UP,
    DeliveryStatus.OUT_FOR_DELIVERY,
)


def open_assignment(db, driver_id):
    """Include inconsistent assignments when checking whether accepting another job is safe."""
    return (
        db.scalar(
            select(Order.id)
            .outerjoin(Delivery, Delivery.order_id == Order.id)
            .where(
                Order.driver_id == driver_id,
                Order.status.not_in(TERMINAL),
                or_(Delivery.id.is_(None), Delivery.status != DeliveryStatus.FAILED),
            )
            .limit(1)
        )
        is not None
        or db.scalar(
            select(Delivery.id)
            .where(
                Delivery.driver_id == driver_id,
                Delivery.status.in_(ACTIVE_DELIVERIES),
                Delivery.settled_at.is_(None),
            )
            .limit(1)
        )
        is not None
    )


def active_order(db, driver_id):
    """A current trip requires a live delivery assigned to the same driver as its order."""
    return db.scalar(
        select(Order)
        .join(Delivery, Delivery.order_id == Order.id)
        .where(
            Order.driver_id == driver_id,
            Order.status.in_(
                (*DISPATCHABLE, OrderStatus.PICKED_UP, OrderStatus.DELIVERING)
            ),
            Delivery.driver_id == driver_id,
            Delivery.status.in_(ACTIVE_DELIVERIES),
            Delivery.settled_at.is_(None),
        )
        .order_by(Delivery.assigned_at, Order.id)
        .limit(1)
    )


def assignment_issues(db, driver_id):
    rows = db.execute(
        select(Order, Delivery)
        .outerjoin(Delivery, Delivery.order_id == Order.id)
        .where(
            or_(
                Order.driver_id == driver_id,
                and_(
                    Delivery.driver_id == driver_id,
                    Delivery.status.in_(ACTIVE_DELIVERIES),
                ),
            )
        )
    ).all()
    issues = []
    valid_count = 0
    for order, delivery in rows:
        reason = None
        if order.status in TERMINAL:
            if (
                delivery
                and delivery.driver_id == driver_id
                and delivery.status in ACTIVE_DELIVERIES
            ):
                reason = "Phiên giao vẫn mở nhưng đơn đã kết thúc."
            else:
                continue
        elif not delivery:
            reason = "Đơn gắn tài xế nhưng thiếu phiên giao hàng."
        elif delivery.driver_id != driver_id or order.driver_id != driver_id:
            reason = "Tài xế trên đơn và phiên giao hàng không khớp."
        elif (
            delivery.status not in ACTIVE_DELIVERIES or delivery.settled_at is not None
        ):
            reason = "Đơn chưa kết thúc nhưng phiên giao hàng không còn hoạt động."
        elif order.status == OrderStatus.PENDING_CONFIRMATION:
            reason = "Quán chưa xác nhận đơn đã gắn tài xế."
        else:
            valid_count += 1
        if reason:
            issues.append(
                {"order_id": order.id, "order_code": order.order_code, "reason": reason}
            )
    if valid_count > 1:
        issues.append(
            {
                "order_id": None,
                "order_code": "",
                "reason": "Tài xế đang có nhiều phiên giao hàng; cần quản trị viên kiểm tra.",
            }
        )
    return issues


def _aware(dt):
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def fresh_gps(driver):
    last_active = _aware(driver.last_active_at)
    return (
        driver.current_latitude is not None
        and driver.current_longitude is not None
        and last_active is not None
        and last_active >= utcnow() - timedelta(seconds=GPS_MAX_AGE_SECONDS)
    )


def driver_data(db, driver):
    wallet = driver.user.wallet
    balance = number(wallet.balance) if wallet else 0
    locked = number(wallet.locked_balance) if wallet else 0
    return {
        "id": driver.id,
        "is_online": driver.is_online,
        "is_busy": open_assignment(db, driver.id),
        "assignment_issues": assignment_issues(db, driver.id),
        "license_plate": driver.license_plate,
        "vehicle_type": driver.vehicle_type.value if driver.vehicle_type else None,
        "latitude": number(driver.current_latitude),
        "longitude": number(driver.current_longitude),
        "location_updated_at": (
            driver.last_active_at.isoformat() if driver.last_active_at else None
        ),
        "gps_is_fresh": bool(fresh_gps(driver)),
        "wallet_balance": balance,
        "wallet_locked_balance": locked,
        "wallet_available_balance": round((balance or 0) - (locked or 0), 2),
        "min_required_balance": number(wallet.min_required_balance) if wallet else 0,
        "is_locked_for_dispatch": (
            bool(wallet.is_locked_for_dispatch) if wallet else False
        ),
    }


def issue_offers(db, driver):
    """Scan nearby DISPATCHABLE orders using PostGIS ST_DWithin (3.0 km primary, 5.0 km fallback).

    A driver gets up to five nearby offers, once per order. DECLINED/expired
    offers are never silently renewed. Other online drivers can still receive
    the order on their next GPS update or merchant dispatch trigger.
    """
    if not driver.is_online or not fresh_gps(driver) or open_assignment(db, driver.id):
        return []
    wallet = driver.user.wallet
    cfg = get_dispatch_config(db)
    now = utcnow()
    pending_count = db.scalar(
        select(func.count())
        .select_from(DriverOffer)
        .where(
            DriverOffer.driver_id == driver.id,
            DriverOffer.status == "OFFERED",
            DriverOffer.expires_at > now,
        )
    )
    slots = max(0, 5 - pending_count)
    if not slots:
        return []

    prior = exists(
        select(DriverOffer.id).where(
            DriverOffer.order_id == Order.id,
            DriverOffer.driver_id == driver.id,
            DriverOffer.dispatch_generation == Order.dispatch_generation,
        )
    )
    active_other_offer = exists(
        select(DriverOffer.id).where(
            DriverOffer.order_id == Order.id,
            DriverOffer.status == "OFFERED",
            DriverOffer.expires_at > now,
        )
    )
    offer_attempts_subq = (
        select(
            DriverOffer.order_id.label("order_id"),
            DriverOffer.dispatch_generation.label("generation"),
            func.count(DriverOffer.id).label("cnt"),
        )
        .group_by(DriverOffer.order_id, DriverOffer.dispatch_generation)
        .subquery()
    )

    created_ids: list[int] = []
    tiers = (
        (cfg["max_dispatch_radius_km"], False),
        (cfg["fallback_dispatch_radius_km"], True),
    )
    use_pg = _is_postgres(db)
    for radius_km, fallback_only in tiers:
        remaining = slots - len(created_ids)
        if remaining <= 0:
            break
        base_filters = [
            Order.status.in_(DISPATCHABLE),
            Order.driver_id.is_(None),
            Delivery.driver_id.is_(None),
            Delivery.status == DeliveryStatus.BROADCASTING,
            Restaurant.is_active.is_(True),
            ~prior,
            func.coalesce(offer_attempts_subq.c.cnt, 0)
            < cfg["max_dispatch_retry_count"],
        ]
        if wallet is not None and wallet.is_locked_for_dispatch:
            base_filters.append(Order.payment_method != PaymentMethod.COD)
        if fallback_only:
            base_filters.append(~active_other_offer)
        if created_ids:
            base_filters.append(Order.id.not_in(created_ids))

        if use_pg:
            driver_pt = func.ST_SetSRID(
                func.ST_MakePoint(
                    float(driver.current_longitude), float(driver.current_latitude)
                ),
                4326,
            )
            within_expr, dist_km_expr = _spatial_within_and_distance(
                db, Restaurant.geom, driver_pt, radius_km
            )
            stmt = (
                select(Order.id)
                .join(Restaurant, Restaurant.id == Order.restaurant_id)
                .join(Delivery, Delivery.order_id == Order.id)
                .outerjoin(
                    offer_attempts_subq,
                    and_(
                        offer_attempts_subq.c.order_id == Order.id,
                        offer_attempts_subq.c.generation == Order.dispatch_generation,
                    ),
                )
                .where(*base_filters, within_expr)
                .order_by(dist_km_expr, Order.created_at, Order.id)
                .limit(remaining)
            )
            tier_order_ids = list(db.scalars(stmt))
        else:
            stmt = (
                select(
                    Order.id,
                    Restaurant.latitude,
                    Restaurant.longitude,
                    Order.created_at,
                )
                .join(Restaurant, Restaurant.id == Order.restaurant_id)
                .join(Delivery, Delivery.order_id == Order.id)
                .outerjoin(
                    offer_attempts_subq,
                    and_(
                        offer_attempts_subq.c.order_id == Order.id,
                        offer_attempts_subq.c.generation == Order.dispatch_generation,
                    ),
                )
                .where(*base_filters)
            )
            candidates = []
            for oid, r_lat, r_lon, created_at in db.execute(stmt).all():
                if r_lat is None or r_lon is None:
                    continue
                d_km = distance_km(
                    driver.current_latitude, driver.current_longitude, r_lat, r_lon
                )
                if d_km <= float(radius_km):
                    candidates.append((d_km, created_at, oid))
            candidates.sort(key=lambda item: (item[0], item[1], item[2]))
            tier_order_ids = [item[2] for item in candidates[:remaining]]

        for order_id in tier_order_ids:
            order = db.scalar(
                select(Order)
                .where(Order.id == order_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            delivery = db.scalar(
                select(Delivery)
                .where(Delivery.order_id == order_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if (
                order is None
                or order.driver_id is not None
                or order.status not in DISPATCHABLE
                or delivery is None
                or delivery.driver_id is not None
                or delivery.status != DeliveryStatus.BROADCASTING
            ):
                continue
            gen = order.dispatch_generation
            db.execute(
                insert(DriverOffer)
                .values(
                    order_id=order_id,
                    driver_id=driver.id,
                    dispatch_generation=gen,
                    status="OFFERED",
                    expires_at=now + timedelta(seconds=cfg["driver_offer_timeout_sec"]),
                )
                .on_conflict_do_update(
                    index_elements=[DriverOffer.order_id, DriverOffer.driver_id],
                    set_={
                        "status": "OFFERED",
                        "responded_at": None,
                        "dispatch_generation": gen,
                        "expires_at": now
                        + timedelta(seconds=cfg["driver_offer_timeout_sec"]),
                    },
                    where=DriverOffer.dispatch_generation < gen,
                )
            )
            created_ids.append(order_id)
    return created_ids


def dispatch_order_to_nearby_drivers(db, order_id: int) -> list[int]:
    """Push-dispatch an order to online fresh-GPS drivers (3.0 km primary, 5.0 km fallback)."""
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None or order.driver_id is not None or order.status not in DISPATCHABLE:
        return []
    restaurant = db.get(Restaurant, order.restaurant_id)
    delivery = db.scalar(
        select(Delivery)
        .where(Delivery.order_id == order.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        not restaurant
        or not restaurant.is_active
        or restaurant.latitude is None
        or restaurant.longitude is None
        or not delivery
        or delivery.driver_id is not None
        or delivery.status != DeliveryStatus.BROADCASTING
    ):
        return []

    cfg = get_dispatch_config(db)
    now = utcnow()
    existing_count = (
        db.scalar(
            select(func.count())
            .select_from(DriverOffer)
            .where(
                DriverOffer.order_id == order.id,
                DriverOffer.dispatch_generation == order.dispatch_generation,
            )
        )
        or 0
    )
    if existing_count >= cfg["max_dispatch_retry_count"]:
        return []

    prior_driver = exists(
        select(DriverOffer.id).where(
            DriverOffer.order_id == order.id,
            DriverOffer.driver_id == Driver.id,
            DriverOffer.dispatch_generation == order.dispatch_generation,
        )
    )
    busy_driver = exists(
        select(Order.id).where(
            Order.driver_id == Driver.id, Order.status.not_in(TERMINAL)
        )
    )
    locked_wallet = exists(
        select(Wallet.id).where(
            Wallet.user_id == Driver.user_id, Wallet.is_locked_for_dispatch.is_(True)
        )
    )
    gps_cutoff = now - timedelta(seconds=GPS_MAX_AGE_SECONDS)
    max_picks = max(1, cfg["max_dispatch_retry_count"] - existing_count)
    use_pg = _is_postgres(db)

    matched_driver_ids: list[int] = []
    for radius_km in (
        (float(order.dispatch_radius_km),)
        if order.dispatch_radius_km
        else (cfg["max_dispatch_radius_km"], cfg["fallback_dispatch_radius_km"])
    ):
        if matched_driver_ids:
            break
        base_filters = [
            Driver.is_online.is_(True),
            Driver.current_latitude.is_not(None),
            Driver.current_longitude.is_not(None),
            Driver.last_active_at >= gps_cutoff,
            User.status == UserStatus.ACTIVE,
            ~prior_driver,
            ~busy_driver,
            ~locked_wallet if order.payment_method == PaymentMethod.COD else True,
        ]
        if use_pg:
            rest_pt = func.ST_SetSRID(
                func.ST_MakePoint(
                    float(restaurant.longitude), float(restaurant.latitude)
                ),
                4326,
            )
            within_expr, dist_km_expr = _spatial_within_and_distance(
                db, Driver.geom, rest_pt, radius_km
            )
            stmt = (
                select(Driver.id)
                .join(User, User.id == Driver.user_id)
                .where(*base_filters, within_expr)
                .order_by(dist_km_expr, Driver.id)
                .limit(max_picks)
            )
            matched_driver_ids = list(db.scalars(stmt))
        else:
            stmt = (
                select(Driver.id, Driver.current_latitude, Driver.current_longitude)
                .join(User, User.id == Driver.user_id)
                .where(*base_filters)
            )
            candidates = []
            for drv_id, d_lat, d_lon in db.execute(stmt).all():
                d_km = distance_km(
                    d_lat, d_lon, restaurant.latitude, restaurant.longitude
                )
                if d_km <= float(radius_km):
                    candidates.append((d_km, drv_id))
            candidates.sort(key=lambda item: (item[0], item[1]))
            matched_driver_ids = [item[1] for item in candidates[:max_picks]]

    for drv_id in matched_driver_ids:
        db.execute(
            insert(DriverOffer)
            .values(
                order_id=order.id,
                driver_id=drv_id,
                dispatch_generation=order.dispatch_generation,
                status="OFFERED",
                expires_at=now + timedelta(seconds=cfg["driver_offer_timeout_sec"]),
            )
            .on_conflict_do_update(
                index_elements=[DriverOffer.order_id, DriverOffer.driver_id],
                set_={
                    "status": "OFFERED",
                    "responded_at": None,
                    "dispatch_generation": order.dispatch_generation,
                    "expires_at": now
                    + timedelta(seconds=cfg["driver_offer_timeout_sec"]),
                },
                where=DriverOffer.dispatch_generation < order.dispatch_generation,
            )
        )
    if matched_driver_ids:
        db.commit()
    return matched_driver_ids


def offer_data(db, driver_id):
    now = utcnow()
    driver = db.get(Driver, driver_id)
    if not driver or not driver.is_online or open_assignment(db, driver_id):
        return []
    cfg = get_dispatch_config(db)
    rows = db.execute(
        select(DriverOffer, Order)
        .join(Order, Order.id == DriverOffer.order_id)
        .join(Delivery, Delivery.order_id == Order.id)
        .where(
            DriverOffer.driver_id == driver_id,
            DriverOffer.status == "OFFERED",
            DriverOffer.expires_at > now,
            DriverOffer.dispatch_generation == Order.dispatch_generation,
            Delivery.driver_id.is_(None),
            Delivery.status == DeliveryStatus.BROADCASTING,
            Order.driver_id.is_(None),
            Order.status.in_(DISPATCHABLE),
        )
        .order_by(DriverOffer.expires_at, DriverOffer.id)
    ).all()
    items = []
    for offer, order in rows:
        dist_pickup = (
            distance_km(
                driver.current_latitude,
                driver.current_longitude,
                order.restaurant.latitude,
                order.restaurant.longitude,
            )
            if driver
            and driver.current_latitude is not None
            and driver.current_longitude is not None
            else None
        )
        delivery_dist = distance_km(
            order.restaurant.latitude,
            order.restaurant.longitude,
            order.delivery_latitude,
            order.delivery_longitude,
        )
        tier = (
            "3km"
            if (dist_pickup is None or dist_pickup <= cfg["max_dispatch_radius_km"])
            else "5km_fallback"
        )
        items.append(
            {
                "order_id": order.id,
                "order_code": order.order_code,
                "restaurant_name": order.restaurant.name,
                "pickup_address": order.restaurant.address,
                "pickup_latitude": number(order.restaurant.latitude),
                "pickup_longitude": number(order.restaurant.longitude),
                "delivery_address": order.delivery_address,
                "dropoff_latitude": number(order.delivery_latitude),
                "dropoff_longitude": number(order.delivery_longitude),
                "distance_to_pickup_km": dist_pickup,
                "delivery_distance_km": delivery_dist,
                "dispatch_radius_tier": tier,
                "payment_method": order.payment_method.value,
                "payment_status": order.payment_status.value,
                "platform_commission": number(
                    money(order.delivery_fee * order.driver_commission_rate)
                ),
                "driver_bonus": number(order.driver_bonus or ZERO),
                "delivery_fee": number(order.delivery_fee),
                "estimated_net_earning": number(
                    money(
                        order.delivery_fee * (1 - order.driver_commission_rate)
                        + (order.driver_bonus or ZERO)
                    )
                ),
                "cod_amount": (
                    number(order.total_amount)
                    if order.payment_method == PaymentMethod.COD
                    and order.payment_status == PaymentStatus.UNPAID
                    else 0
                ),
                "expires_at": offer.expires_at.isoformat(),
                "seconds_remaining": max(
                    0, ceil((_aware(offer.expires_at) - now).total_seconds())
                ),
            }
        )
    return items


def trip_data(order):
    delivery = order.delivery
    if order.status == OrderStatus.COMPLETED:
        step = "DELIVERED"
    elif delivery and delivery.picked_up_at:
        step = "PICKED_UP"
    elif delivery and delivery.arrived_at_store_at:
        step = "ARRIVED_AT_STORE"
    else:
        step = "ASSIGNED"
    return {
        "order_id": order.id,
        "order_code": order.order_code,
        "status": customer_status(order.status),
        "internal_status": order.status.value,
        "step": step,
        "pickup": {
            "name": order.restaurant.name,
            "address": order.restaurant.address,
            "latitude": number(order.restaurant.latitude),
            "longitude": number(order.restaurant.longitude),
            "phone": order.restaurant.phone,
        },
        "dropoff": {
            "address": order.delivery_address,
            "latitude": number(order.delivery_latitude),
            "longitude": number(order.delivery_longitude),
            "customer_name": order.recipient_name or order.customer.full_name,
            "phone": order.recipient_phone or order.customer.phone,
            "note": order.customer_note,
        },
        "items": [
            {
                "name": item.item_name_snapshot,
                "quantity": item.quantity,
                "note": item.item_note,
            }
            for item in order.items
        ],
        "payment_method": order.payment_method.value,
        "payment_status": order.payment_status.value,
        "cod_amount_due": (
            number(order.total_amount)
            if order.payment_method == PaymentMethod.COD
            and order.payment_status == PaymentStatus.UNPAID
            else 0
        ),
        "delivery_distance_km": number(delivery.distance_km) if delivery else None,
        "platform_commission": number(
            money(order.delivery_fee * order.driver_commission_rate)
        ),
        "driver_bonus": number(order.driver_bonus or ZERO),
        "estimated_net_earning": (
            number(delivery.driver_net_earning) if delivery else None
        ),
        "delivery_fee": number(order.delivery_fee),
        "driver_commission_rate": number(order.driver_commission_rate),
        "net_earning": number(delivery.driver_net_earning) if delivery else None,
        "proof_image_url": (
            f"/api/v1/orders/{order.id}/delivery-proof"
            if delivery and delivery.proof_image_url
            else None
        ),
    }


def record_location(db, user, payload) -> dict:
    """Persist driver GPS point, log breadcrumbs, flag impossible jumps, scan offers & broadcast realtime."""
    driver = profile(db, user.id, lock=True)
    cfg = get_dispatch_config(db)
    now = utcnow()

    prev_lat, prev_lon = driver.current_latitude, driver.current_longitude
    prev_ts = _aware(driver.last_active_at)
    moved_km = None
    implied_speed_kmh = None
    heading = payload.heading

    if prev_lat is not None and prev_lon is not None:
        moved_km = distance_km(prev_lat, prev_lon, payload.latitude, payload.longitude)
        if heading is None and moved_km >= 0.005:
            heading = compute_bearing_deg(
                prev_lat, prev_lon, payload.latitude, payload.longitude
            )
        if prev_ts is not None:
            dt_sec = max(0.5, (now - prev_ts).total_seconds())
            implied_speed_kmh = round(moved_km / (dt_sec / 3600.0), 2)

    speed_val = (
        payload.speed_kmh if payload.speed_kmh is not None else implied_speed_kmh
    )
    is_anomaly = bool(
        implied_speed_kmh is not None
        and implied_speed_kmh > cfg["max_plausible_speed_kmh"]
        and (moved_km or 0) > 0.5
    )
    if speed_val is not None:
        # Clamp to NUMERIC(6, 2) max (9999.99) so extreme GPS jumps log safely in PostgreSQL.
        speed_val = round(min(float(speed_val), 9999.99), 2)

    driver.current_latitude = payload.latitude
    driver.current_longitude = payload.longitude
    driver.last_active_at = now
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        driver.geom = f"POINT({float(payload.longitude)} {float(payload.latitude)})"
    db.flush()  # PostgreSQL recalculates geom; dispatch uses the new PostGIS point.

    active = active_order(db, driver.id)
    db.add(
        DriverLocationLog(
            driver_id=driver.id,
            order_id=active.id if active else None,
            latitude=payload.latitude,
            longitude=payload.longitude,
            heading=heading,
            speed_kmh=speed_val,
            accuracy_m=payload.accuracy_m,
            is_anomaly=is_anomaly,
            recorded_at=now,
        )
    )

    if not active:
        issue_offers(db, driver)

    dist_pickup_m = None
    dist_dropoff_m = None
    within_pickup_geofence = None
    within_dropoff_geofence = None
    eta_minutes = None
    if active:
        pickup_km = distance_km(
            payload.latitude,
            payload.longitude,
            active.restaurant.latitude,
            active.restaurant.longitude,
        )
        dropoff_km = distance_km(
            payload.latitude,
            payload.longitude,
            active.delivery_latitude,
            active.delivery_longitude,
        )
        dist_pickup_m = round(pickup_km * 1000.0, 1)
        dist_dropoff_m = round(dropoff_km * 1000.0, 1)
        geofence_m = cfg["geofence_arrival_radius_m"]
        within_pickup_geofence = dist_pickup_m <= geofence_m
        within_dropoff_geofence = dist_dropoff_m <= geofence_m
        target_km = (
            dropoff_km
            if (active.delivery and active.delivery.picked_up_at)
            else pickup_km
        )
        eta_minutes = max(1, ceil(target_km / 22.0 * 60))

    db.commit()
    db.refresh(driver)

    drv_payload = driver_data(db, driver)
    gps_telemetry = {
        "heading": heading,
        "speed_kmh": speed_val,
        "accuracy_m": payload.accuracy_m,
        "is_anomaly": is_anomaly,
        "active_order_id": active.id if active else None,
        "distance_to_pickup_m": dist_pickup_m,
        "distance_to_dropoff_m": dist_dropoff_m,
        "within_pickup_geofence": within_pickup_geofence,
        "within_dropoff_geofence": within_dropoff_geofence,
        "eta_minutes": eta_minutes,
    }

    if active:
        gps_hub.notify_order(active.id)
    gps_hub.broadcast_admin_sync(
        {
            "event": "DRIVER_LOCATION_UPDATED",
            "driver": drv_payload,
            "gps_telemetry": gps_telemetry,
        }
    )

    return {
        "driver": drv_payload,
        "offers": offer_data(db, driver.id) if driver.is_online else [],
        "gps_telemetry": gps_telemetry,
    }


def route_history_data(db, order) -> dict:
    """Return ordered GPS breadcrumbs for an order (hides live coords if terminal)."""
    live = order.driver is not None and order.status not in TERMINAL
    rows = list(
        db.scalars(
            select(DriverLocationLog)
            .where(DriverLocationLog.order_id == order.id)
            .order_by(DriverLocationLog.recorded_at.asc(), DriverLocationLog.id.asc())
            .limit(500)
        )
    )
    breadcrumbs = [
        {
            "latitude": number(r.latitude),
            "longitude": number(r.longitude),
            "heading": number(r.heading),
            "speed_kmh": number(r.speed_kmh),
            "accuracy_m": number(r.accuracy_m),
            "is_anomaly": bool(r.is_anomaly),
            "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
        }
        for r in rows
    ]
    return {
        "order_id": order.id,
        "order_code": order.order_code,
        "status": customer_status(order.status),
        "internal_status": order.status.value,
        "pickup": {
            "name": order.restaurant.name,
            "address": order.restaurant.address,
            "latitude": number(order.restaurant.latitude),
            "longitude": number(order.restaurant.longitude),
        },
        "dropoff": {
            "address": order.delivery_address,
            "latitude": number(order.delivery_latitude),
            "longitude": number(order.delivery_longitude),
        },
        "current_driver": (
            {
                "id": order.driver.id,
                "name": order.driver.user.full_name,
                "license_plate": order.driver.license_plate,
                "latitude": number(order.driver.current_latitude) if live else None,
                "longitude": number(order.driver.current_longitude) if live else None,
                "location_updated_at": (
                    order.driver.last_active_at.isoformat()
                    if live and order.driver.last_active_at
                    else None
                ),
            }
            if order.driver
            else None
        ),
        "breadcrumbs": breadcrumbs,
        "total_points": len(breadcrumbs),
    }


def locked_order(db, order_id):
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise HTTPException(404, "Không tìm thấy đơn hàng.")
    return order


def locked_delivery(db, order_id):
    delivery = db.scalar(
        select(Delivery)
        .where(Delivery.order_id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if delivery is None:
        raise HTTPException(409, "Đơn chưa có phiên điều phối.")
    return delivery


def respond(db, user, order_id, action, *, actor=None):
    # Consistent lock order with complete/cancel: Order -> User/Driver -> Delivery -> Wallet.
    order = locked_order(db, order_id)
    driver = profile(db, user.id, lock=True)
    delivery = locked_delivery(db, order_id)
    offer = db.scalar(
        select(DriverOffer)
        .where(DriverOffer.order_id == order_id, DriverOffer.driver_id == driver.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if offer is None:
        raise HTTPException(404, "Cuốc xe không được mời cho tài xế này.")
    if (
        action == "ACCEPT"
        and offer.status == "ACCEPTED"
        and order.driver_id == driver.id
        and order.status not in TERMINAL
    ):
        return {"action": "ACCEPT", "trip": trip_data(order), "idempotent": True}
    if action == "DECLINE" and offer.status == "DECLINED":
        return {"action": "DECLINE", "order_id": order_id, "idempotent": True}
    if offer.status != "OFFERED" or _aware(offer.expires_at) <= utcnow():
        raise HTTPException(409, "Lời mời đã hết thời gian hoặc đã được xử lý.")
    if action == "DECLINE":
        offer.status, offer.responded_at = "DECLINED", utcnow()
        audit.record(db, user.id, "DRIVER_OFFER_DECLINED", "order", order.id)
        db.commit()
        gps_hub.broadcast_admin_sync(
            {"event": "OFFER_DECLINED", "order_id": order.id, "driver_id": driver.id}
        )
        return {"action": "DECLINE", "order_id": order.id, "idempotent": False}
    if (
        not driver.is_online
        or not fresh_gps(driver)
        or open_assignment(db, driver.id)
        or order.driver_id is not None
        or delivery.driver_id is not None
        or order.status not in DISPATCHABLE
        or delivery.status != DeliveryStatus.BROADCASTING
        or not order.restaurant.is_active
    ):
        raise HTTPException(409, "Tài xế/đơn không còn đủ điều kiện nhận cuốc.")
    cfg = get_dispatch_config(db)
    radius = float(order.dispatch_radius_km or cfg["fallback_dispatch_radius_km"])
    if _is_postgres(db):
        _, dist_km_expr = _spatial_within_and_distance(
            db, Restaurant.geom, Driver.geom, radius
        )
        pickup_distance = db.scalar(
            select(dist_km_expr)
            .select_from(Restaurant)
            .join(Driver, Driver.id == driver.id)
            .where(Restaurant.id == order.restaurant_id)
        )
    elif (
        driver.current_latitude is not None
        and driver.current_longitude is not None
        and order.restaurant
    ):
        pickup_distance = distance_km(
            driver.current_latitude,
            driver.current_longitude,
            order.restaurant.latitude,
            order.restaurant.longitude,
        )
    else:
        pickup_distance = None
    if pickup_distance is None or pickup_distance > radius:
        raise HTTPException(409, "Tài xế đã ra ngoài bán kính nhận cuốc.")
    wallet = wallets_for(db, {user.id: WalletOwner.DRIVER})[user.id]
    net = money(
        order.delivery_fee * (1 - order.driver_commission_rate)
        + (order.driver_bonus or ZERO)
    )
    reserve = cod_reserve(order, net)
    required = max(reserve, wallet.min_required_balance) if reserve > ZERO else ZERO
    if reserve > ZERO and (
        wallet.is_locked_for_dispatch
        or wallet.balance - wallet.locked_balance < required
    ):
        raise HTTPException(
            409, "Ví tài xế đang khóa hoặc thiếu tiền khả dụng để đảm bảo COD."
        )
    wallet.locked_balance += reserve
    wallet.is_locked_for_dispatch = (
        wallet.balance - wallet.locked_balance < wallet.min_required_balance
    )
    delivery.cod_reserved_amount = reserve
    delivery.cod_reserve_released_at = None
    delivery.driver_id, delivery.status = driver.id, DeliveryStatus.ASSIGNED
    delivery.driver_net_earning = net
    delivery.assigned_at = utcnow()
    order.driver_id = driver.id
    driver.is_busy = True
    offer.status, offer.responded_at = "ACCEPTED", utcnow()
    db.execute(
        update(DriverOffer)
        .where(
            DriverOffer.order_id == order.id,
            DriverOffer.driver_id != driver.id,
            DriverOffer.status == "OFFERED",
        )
        .values(status="CANCELLED")
    )
    audit.record(
        db,
        actor.id if actor else user.id,
        "ADMIN_DRIVER_ASSIGNED" if actor else "DRIVER_OFFER_ACCEPTED",
        "order",
        order.id,
        after={"driver_id": driver.id, "cod_reserved_amount": number(reserve)},
    )
    db.commit()
    gps_hub.notify_order(order.id)
    gps_hub.broadcast_admin_sync(
        {
            "event": "OFFER_ACCEPTED",
            "order_id": order.id,
            "order_code": order.order_code,
            "driver_id": driver.id,
        }
    )
    return {"action": "ACCEPT", "trip": trip_data(order), "idempotent": False}


def owned_trip_locked(db, user, order_id):
    order = locked_order(db, order_id)
    driver = profile(db, user.id, lock=True)
    if order.driver_id != driver.id:
        raise HTTPException(404, "Không tìm thấy cuốc xe của tài xế.")
    delivery = locked_delivery(db, order_id)
    if delivery.driver_id != driver.id:
        raise HTTPException(409, "Tài xế của phiên giao hàng không khớp đơn.")
    return order, driver, delivery


def progress(db, user, order_id, step, *, cod_collected=False, proof_name=None):
    if step == "DELIVERED":
        return complete(
            db, user, order_id, cod_collected=cod_collected, proof_name=proof_name
        )
    order, driver, delivery = owned_trip_locked(db, user, order_id)
    if order.status in TERMINAL:
        raise HTTPException(409, "Đơn đã kết thúc.")
    geofence_warning = None
    if step == "ARRIVED_AT_STORE":
        if delivery.picked_up_at:
            raise HTTPException(409, "Không thể lùi tiến trình sau khi lấy hàng.")
        if delivery.status != DeliveryStatus.ASSIGNED:
            raise HTTPException(409, "Cuốc xe chưa được phân công hợp lệ.")
        if delivery.arrived_at_store_at:
            return {"trip": trip_data(order), "idempotent": True}
        if (
            fresh_gps(driver)
            and order.restaurant
            and order.restaurant.latitude is not None
            and order.restaurant.longitude is not None
        ):
            dist_m = (
                distance_km(
                    driver.current_latitude,
                    driver.current_longitude,
                    order.restaurant.latitude,
                    order.restaurant.longitude,
                )
                * 1000.0
            )
            radius_m = get_dispatch_config(db)["geofence_arrival_radius_m"]
            if dist_m > max(radius_m * 4, 2000.0):
                raise HTTPException(
                    409,
                    f"Tài xế đang cách quán {int(dist_m)}m. Vui lòng di chuyển đến gần quán hơn.",
                )
            if dist_m > radius_m:
                geofence_warning = f"Cách quán {int(dist_m)}m (ngưỡng {int(radius_m)}m)"
        delivery.arrived_at_store_at = utcnow()
    elif step == "PICKED_UP":
        if delivery.picked_up_at:
            return {"trip": trip_data(order), "idempotent": True}
        if not delivery.arrived_at_store_at or order.status not in {
            OrderStatus.READY_FOR_PICKUP,
            OrderStatus.WAITING_FOR_DRIVER,
        }:
            raise HTTPException(
                409, "Cần đến quán và quán phải chuẩn bị xong món trước khi lấy hàng."
            )
        delivery.picked_up_at = utcnow()
        delivery.status = DeliveryStatus.PICKED_UP
        order.status = OrderStatus.DELIVERING
    audit_after = {"step": step, "status": order.status.value}
    if geofence_warning:
        audit_after["geofence_warning"] = geofence_warning
    audit.record(
        db,
        user.id,
        "DRIVER_STEP_CHANGED",
        "order",
        order.id,
        after=audit_after,
    )
    db.commit()
    gps_hub.notify_order(order.id)
    gps_hub.broadcast_admin_sync(
        {
            "event": "TRIP_STEP_CHANGED",
            "order_id": order.id,
            "driver_id": driver.id,
            "step": step,
        }
    )
    res = {"trip": trip_data(order), "idempotent": False}
    if geofence_warning:
        res["geofence_warning"] = geofence_warning
    return res


def complete(db, user, order_id, *, cod_collected=False, proof_name=None):
    order, driver, delivery = owned_trip_locked(db, user, order_id)
    if order.status == OrderStatus.COMPLETED and delivery.settled_at:
        return {"trip": trip_data(order), "idempotent": True}
    if (
        order.status not in {OrderStatus.DELIVERING, OrderStatus.PICKED_UP}
        or not delivery.picked_up_at
        or delivery.status
        not in {DeliveryStatus.PICKED_UP, DeliveryStatus.OUT_FOR_DELIVERY}
    ):
        raise HTTPException(409, "Chỉ hoàn tất cuốc đã lấy hàng và đang giao.")
    geofence_warning = None
    if (
        fresh_gps(driver)
        and order.delivery_latitude is not None
        and order.delivery_longitude is not None
    ):
        dist_m = (
            distance_km(
                driver.current_latitude,
                driver.current_longitude,
                order.delivery_latitude,
                order.delivery_longitude,
            )
            * 1000.0
        )
        radius_m = get_dispatch_config(db)["geofence_arrival_radius_m"]
        if dist_m > radius_m:
            if not proof_name and dist_m > max(radius_m * 4, 2000.0):
                raise HTTPException(
                    422,
                    f"Vị trí hiện tại cách điểm giao {int(dist_m)}m. Vui lòng đến gần điểm giao hoặc tải ảnh chứng minh.",
                )
            geofence_warning = f"Cách điểm giao {int(dist_m)}m (ngưỡng {int(radius_m)}m)"
    payments = list(
        db.scalars(
            select(Payment)
            .where(Payment.order_id == order.id)
            .with_for_update()
            .order_by(Payment.id)
        )
    )
    unpaid_cod = (
        order.payment_method == PaymentMethod.COD
        and order.payment_status == PaymentStatus.UNPAID
    )
    if unpaid_cod:
        if not cod_collected:
            raise HTTPException(
                422, "Cần xác nhận cod_collected=true trước khi hoàn tất đơn COD."
            )
        if (
            not payments
            or any(
                p.method != PaymentMethod.COD or p.status != PaymentStatus.UNPAID
                for p in payments
            )
            or sum((p.amount for p in payments), ZERO) != order.total_amount
        ):
            raise HTTPException(409, "Giao dịch COD không khớp tổng đơn.")
    else:
        if (
            order.payment_status != PaymentStatus.PAID
            or sum((p.amount for p in payments if p.status == PaymentStatus.PAID), ZERO)
            != order.total_amount
        ):
            raise HTTPException(409, "Đơn trả trước chưa được xác nhận thanh toán đủ.")
        if not proof_name:
            raise HTTPException(
                422, "Đơn trả trước cần upload ảnh giao hàng ở trường proof."
            )
    owners = {
        user.id: WalletOwner.DRIVER,
        order.restaurant.owner_id: WalletOwner.RESTAURANT,
    }
    wallets = wallets_for(db, owners)
    driver_wallet = wallets[user.id]
    release_reserve(driver_wallet, delivery)
    # Net income is credited once. For COD, collected cash is then settled by
    # debiting the total collected. Cash in hand + wallet change = net income.
    net = money(delivery.driver_net_earning)
    post(
        db,
        driver_wallet,
        order.id,
        WalletTxType.DELIVERY_EARNING,
        net,
        f"Thu nhập giao đơn {order.order_code}",
    )
    if unpaid_cod:
        post(
            db,
            driver_wallet,
            order.id,
            WalletTxType.COD_DEDUCTION,
            -order.total_amount,
            f"Quyết toán tiền mặt COD {order.order_code}",
        )
        delivery.cod_collected_amount = order.total_amount
        for payment in payments:
            payment.status, payment.paid_at = PaymentStatus.PAID, utcnow()
        order.payment_status = PaymentStatus.PAID
    merchant_net = money(order.subtotal_amount * (1 - order.restaurant_commission_rate))
    post(
        db,
        wallets[order.restaurant.owner_id],
        order.id,
        WalletTxType.RESTAURANT_PAYOUT,
        merchant_net,
        f"Doanh thu quán sau hoa hồng {order.order_code}",
    )
    now = utcnow()
    order.status, order.delivered_at = OrderStatus.COMPLETED, now
    delivery.status, delivery.delivered_at, delivery.settled_at = (
        DeliveryStatus.DELIVERED,
        now,
        now,
    )
    delivery.proof_image_url = proof_name
    driver.is_busy = (
        db.scalar(
            select(Order.id)
            .where(
                Order.driver_id == driver.id,
                Order.id != order.id,
                Order.status.not_in(TERMINAL),
            )
            .limit(1)
        )
        is not None
    )
    driver.wallet_balance = (
        driver_wallet.balance
    )  # legacy denormalized field, synchronized here
    audit_after = {
        "driver_id": driver.id,
        "net_earning": number(net),
        "cod_collected": number(delivery.cod_collected_amount),
        "merchant_payout": number(merchant_net),
    }
    if geofence_warning:
        audit_after["geofence_warning"] = geofence_warning
    audit.record(
        db,
        user.id,
        "DELIVERY_COMPLETED",
        "order",
        order.id,
        after=audit_after,
    )
    db.commit()
    gps_hub.notify_order(order.id)
    gps_hub.broadcast_admin_sync(
        {"event": "DELIVERY_COMPLETED", "order_id": order.id, "driver_id": driver.id}
    )
    res = {"trip": trip_data(order), "idempotent": False}
    if geofence_warning:
        res["geofence_warning"] = geofence_warning
    return res


def release_trip(db, user, order_id, *, reason: str | None = None):
    order, driver, delivery = owned_trip_locked(db, user, order_id)
    if order.status in TERMINAL:
        raise HTTPException(409, "Đơn đã kết thúc.")
    if delivery.picked_up_at is not None or delivery.status != DeliveryStatus.ASSIGNED:
        raise HTTPException(409, "Không thể nhả cuốc sau khi đã lấy hàng.")
    if delivery.cod_reserved_amount and delivery.cod_reserved_amount > ZERO:
        driver_wallet = wallets_for(db, {user.id: WalletOwner.DRIVER})[user.id]
        release_reserve(driver_wallet, delivery)
        driver.wallet_balance = driver_wallet.balance
    order.driver_id = None
    order.dispatch_generation += 1
    delivery.driver_id = None
    delivery.status = DeliveryStatus.BROADCASTING
    delivery.assigned_at = None
    delivery.arrived_at_store_at = None
    db.execute(
        update(DriverOffer)
        .where(DriverOffer.order_id == order.id, DriverOffer.status == "OFFERED")
        .values(status="CANCELLED")
    )
    driver.is_busy = open_assignment(db, driver.id)
    audit.record(
        db,
        user.id,
        "DRIVER_RELEASED_TRIP",
        "order",
        order.id,
        after={
            "driver_id": driver.id,
            "dispatch_generation": order.dispatch_generation,
        },
        reason=reason,
    )
    db.commit()
    gps_hub.notify_order(order.id)
    gps_hub.broadcast_admin_sync(
        {"event": "TRIP_RELEASED", "order_id": order.id, "driver_id": driver.id}
    )
    matched = dispatch_order_to_nearby_drivers(db, order.id)
    for drv_id in matched:
        gps_hub.push_to_driver_sync(
            drv_id, {"event": "NEW_OFFER", "offers": offer_data(db, drv_id)}
        )
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status.value,
        "delivery_status": delivery.status.value,
        "driver": driver_data(db, driver),
        "redispatched_driver_ids": matched,
    }


def fail_trip(db, user, order_id, *, reason: str, proof_name: str):
    order, driver, delivery = owned_trip_locked(db, user, order_id)
    if delivery.status == DeliveryStatus.FAILED:
        return {
            "trip": trip_data(order),
            "driver": driver_data(db, driver),
            "idempotent": True,
        }
    if (
        order.status not in {OrderStatus.DELIVERING, OrderStatus.PICKED_UP}
        or not delivery.picked_up_at
        or delivery.status
        not in {DeliveryStatus.PICKED_UP, DeliveryStatus.OUT_FOR_DELIVERY}
    ):
        raise HTTPException(409, "Chỉ báo giao thất bại cho cuốc đã lấy hàng và đang giao.")
    delivery.status = DeliveryStatus.FAILED
    delivery.proof_image_url = proof_name
    order.reject_or_cancel_reason = reason.strip()
    driver.is_busy = open_assignment(db, driver.id)
    audit.record(
        db,
        user.id,
        "DELIVERY_FAILED",
        "order",
        order.id,
        after={"driver_id": driver.id, "proof": proof_name},
        reason=reason.strip(),
    )
    db.commit()
    gps_hub.notify_order(order.id)
    gps_hub.broadcast_admin_sync(
        {
            "event": "DELIVERY_FAILED",
            "order_id": order.id,
            "driver_id": driver.id,
            "reason": reason.strip(),
        }
    )
    return {
        "trip": trip_data(order),
        "driver": driver_data(db, driver),
        "idempotent": False,
    }
