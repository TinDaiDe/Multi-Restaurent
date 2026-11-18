"""Driver dispatch and delivery state machine backed by PostgreSQL/PostGIS."""
from datetime import timedelta, timezone
from decimal import Decimal
from math import ceil

from fastapi import HTTPException
from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.model.entities import (Delivery, DeliveryStatus, Driver, Order, OrderStatus, Payment,
                                PaymentMethod, PaymentStatus, Restaurant, UserRole, WalletOwner,
                                WalletTxType, utcnow)
from app.model.operations import DriverOffer
from app.services import audit
from app.services.auth import require_role
from app.services.customer import TERMINAL, customer_status, number
from app.services.fees import money
from app.services.finance import cod_reserve, post, release_reserve, wallets_for

OFFER_SECONDS = 30
GPS_MAX_AGE_SECONDS = 120
DISPATCH_RADIUS_KM = 7
DISPATCHABLE = {OrderStatus.CONFIRMED, OrderStatus.PREPARING, OrderStatus.READY_FOR_PICKUP, OrderStatus.WAITING_FOR_DRIVER}
ZERO = Decimal("0.00")


def profile(db, user_id, *, lock=False):
    require_role(db, user_id, UserRole.DRIVER, lock=lock)
    stmt = select(Driver).where(Driver.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    driver = db.scalar(stmt)
    if not driver:
        raise HTTPException(404, "Chưa có hồ sơ tài xế.")
    return driver


def active_order(db, driver_id):
    return db.scalar(select(Order).where(Order.driver_id == driver_id, Order.status.not_in(TERMINAL))
                     .order_by(Order.id).limit(1))


def _aware(dt):
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def fresh_gps(driver):
    last_active = _aware(driver.last_active_at)
    return (driver.current_latitude is not None and driver.current_longitude is not None
            and last_active is not None
            and last_active >= utcnow() - timedelta(seconds=GPS_MAX_AGE_SECONDS))


def driver_data(db, driver):
    wallet = driver.user.wallet
    return {"id": driver.id, "is_online": driver.is_online, "is_busy": active_order(db, driver.id) is not None,
            "latitude": number(driver.current_latitude), "longitude": number(driver.current_longitude),
            "location_updated_at": driver.last_active_at.isoformat() if driver.last_active_at else None,
            "gps_is_fresh": bool(fresh_gps(driver)),
            "wallet_balance": number(wallet.balance) if wallet else 0,
            "wallet_locked_balance": number(wallet.locked_balance) if wallet else 0}


def issue_offers(db, driver):
    """Called on GPS/status writes. Current-trip GET is read-only.

    A driver gets up to five nearby offers, once per order. DECLINED/expired
    offers are never silently renewed. Other online drivers can still receive
    the order on their next GPS update.
    """
    if not driver.is_online or not fresh_gps(driver) or active_order(db, driver.id):
        return
    wallet = driver.user.wallet
    if wallet is not None and wallet.is_locked_for_dispatch:
        return
    now = utcnow()
    pending_count = db.scalar(select(func.count()).select_from(DriverOffer)
                              .where(DriverOffer.driver_id == driver.id, DriverOffer.status == "OFFERED", DriverOffer.expires_at > now))
    slots = max(0, 5 - pending_count)
    if not slots:
        return
    distance = func.ST_DistanceSphere(Restaurant.geom, driver.geom) / 1000
    prior = exists(select(DriverOffer.id).where(DriverOffer.order_id == Order.id, DriverOffer.driver_id == driver.id))
    stmt = (select(Order.id).join(Restaurant, Restaurant.id == Order.restaurant_id)
            .join(Delivery, Delivery.order_id == Order.id)
            .where(Order.status.in_(DISPATCHABLE), Order.driver_id.is_(None), Delivery.driver_id.is_(None),
                   Delivery.status == DeliveryStatus.BROADCASTING, Restaurant.is_active.is_(True),
                   distance <= DISPATCH_RADIUS_KM, ~prior)
            .order_by(distance, Order.created_at, Order.id).limit(slots))
    for order_id in list(db.scalars(stmt)):
        db.execute(insert(DriverOffer).values(order_id=order_id, driver_id=driver.id, status="OFFERED",
                                            expires_at=now + timedelta(seconds=OFFER_SECONDS))
                   .on_conflict_do_nothing(index_elements=[DriverOffer.order_id, DriverOffer.driver_id]))


def offer_data(db, driver_id):
    now = utcnow()
    rows = db.execute(select(DriverOffer, Order).join(Order, Order.id == DriverOffer.order_id)
                      .where(DriverOffer.driver_id == driver_id, DriverOffer.status == "OFFERED",
                             DriverOffer.expires_at > now, Order.driver_id.is_(None), Order.status.in_(DISPATCHABLE))
                      .order_by(DriverOffer.expires_at, DriverOffer.id)).all()
    return [{"order_id": order.id, "order_code": order.order_code, "restaurant_name": order.restaurant.name,
             "pickup_address": order.restaurant.address, "delivery_address": order.delivery_address,
             "delivery_fee": number(order.delivery_fee),
             "estimated_net_earning": number(money(order.delivery_fee * (1 - order.driver_commission_rate))),
             "cod_amount": number(order.total_amount) if order.payment_method == PaymentMethod.COD and order.payment_status == PaymentStatus.UNPAID else 0,
             "expires_at": offer.expires_at.isoformat(), "seconds_remaining": max(0, ceil((_aware(offer.expires_at) - now).total_seconds()))}
            for offer, order in rows]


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
    return {"order_id": order.id, "order_code": order.order_code, "status": customer_status(order.status),
            "internal_status": order.status.value, "step": step,
            "pickup": {"name": order.restaurant.name, "address": order.restaurant.address,
                       "latitude": number(order.restaurant.latitude), "longitude": number(order.restaurant.longitude),
                       "phone": order.restaurant.phone},
            "dropoff": {"address": order.delivery_address, "latitude": number(order.delivery_latitude),
                        "longitude": number(order.delivery_longitude), "customer_name": order.customer.full_name,
                        "phone": order.customer.phone, "note": order.customer_note},
            "items": [{"name": item.item_name_snapshot, "quantity": item.quantity, "note": item.item_note} for item in order.items],
            "payment_method": order.payment_method.value, "payment_status": order.payment_status.value,
            "cod_amount_due": number(order.total_amount) if order.payment_method == PaymentMethod.COD and order.payment_status == PaymentStatus.UNPAID else 0,
            "delivery_fee": number(order.delivery_fee), "driver_commission_rate": number(order.driver_commission_rate),
            "net_earning": number(delivery.driver_net_earning) if delivery else None,
            "proof_image_url": f"/api/v1/orders/{order.id}/delivery-proof" if delivery and delivery.proof_image_url else None}


def locked_order(db, order_id):
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update().execution_options(populate_existing=True))
    if order is None:
        raise HTTPException(404, "Không tìm thấy đơn hàng.")
    return order


def locked_delivery(db, order_id):
    delivery = db.scalar(select(Delivery).where(Delivery.order_id == order_id).with_for_update().execution_options(populate_existing=True))
    if delivery is None:
        raise HTTPException(409, "Đơn chưa có phiên điều phối.")
    return delivery


def respond(db, user, order_id, action):
    # Consistent lock order with complete/cancel: Order -> User/Driver -> Delivery -> Wallet.
    order = locked_order(db, order_id)
    driver = profile(db, user.id, lock=True)
    delivery = locked_delivery(db, order_id)
    offer = db.scalar(select(DriverOffer).where(DriverOffer.order_id == order_id, DriverOffer.driver_id == driver.id)
                      .with_for_update().execution_options(populate_existing=True))
    if offer is None:
        raise HTTPException(404, "Cuốc xe không được mời cho tài xế này.")
    if action == "ACCEPT" and offer.status == "ACCEPTED" and order.driver_id == driver.id and order.status not in TERMINAL:
        return {"action": "ACCEPT", "trip": trip_data(order), "idempotent": True}
    if action == "DECLINE" and offer.status == "DECLINED":
        return {"action": "DECLINE", "order_id": order_id, "idempotent": True}
    if offer.status != "OFFERED" or _aware(offer.expires_at) <= utcnow():
        raise HTTPException(409, "Lời mời đã hết thời gian hoặc đã được xử lý.")
    if action == "DECLINE":
        offer.status, offer.responded_at = "DECLINED", utcnow()
        audit.record(db, user.id, "DRIVER_OFFER_DECLINED", "order", order.id)
        db.commit()
        return {"action": "DECLINE", "order_id": order.id, "idempotent": False}
    if (not driver.is_online or not fresh_gps(driver) or active_order(db, driver.id) is not None
            or order.driver_id is not None or delivery.driver_id is not None or order.status not in DISPATCHABLE
            or delivery.status != DeliveryStatus.BROADCASTING or not order.restaurant.is_active):
        raise HTTPException(409, "Tài xế/đơn không còn đủ điều kiện nhận cuốc.")
    pickup_distance = db.scalar(select(func.ST_DistanceSphere(Restaurant.geom, Driver.geom) / 1000)
                                .select_from(Restaurant).join(Driver, Driver.id == driver.id)
                                .where(Restaurant.id == order.restaurant_id))
    if pickup_distance is None or pickup_distance > DISPATCH_RADIUS_KM:
        raise HTTPException(409, "Tài xế đã ra ngoài bán kính nhận cuốc.")
    wallet = wallets_for(db, {user.id: WalletOwner.DRIVER})[user.id]
    net = money(order.delivery_fee * (1 - order.driver_commission_rate))
    reserve = cod_reserve(order, net)
    if wallet.is_locked_for_dispatch or wallet.balance - wallet.locked_balance < reserve:
        raise HTTPException(409, "Ví tài xế đang khóa hoặc thiếu tiền khả dụng để đảm bảo COD.")
    wallet.locked_balance += reserve
    delivery.cod_reserved_amount = reserve
    delivery.driver_id, delivery.status = driver.id, DeliveryStatus.ASSIGNED
    delivery.driver_net_earning = net
    delivery.assigned_at = utcnow()
    order.driver_id = driver.id
    driver.is_busy = True
    offer.status, offer.responded_at = "ACCEPTED", utcnow()
    db.execute(update(DriverOffer).where(DriverOffer.order_id == order.id, DriverOffer.driver_id != driver.id,
                                        DriverOffer.status == "OFFERED").values(status="CANCELLED"))
    audit.record(db, user.id, "DRIVER_OFFER_ACCEPTED", "order", order.id,
                 after={"driver_id": driver.id, "cod_reserved_amount": number(reserve)})
    db.commit()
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
        return complete(db, user, order_id, cod_collected=cod_collected, proof_name=proof_name)
    order, driver, delivery = owned_trip_locked(db, user, order_id)
    if order.status in TERMINAL:
        raise HTTPException(409, "Đơn đã kết thúc.")
    if step == "ARRIVED_AT_STORE":
        if delivery.picked_up_at:
            raise HTTPException(409, "Không thể lùi tiến trình sau khi lấy hàng.")
        if delivery.status != DeliveryStatus.ASSIGNED:
            raise HTTPException(409, "Cuốc xe chưa được phân công hợp lệ.")
        if delivery.arrived_at_store_at:
            return {"trip": trip_data(order), "idempotent": True}
        delivery.arrived_at_store_at = utcnow()
    elif step == "PICKED_UP":
        if delivery.picked_up_at:
            return {"trip": trip_data(order), "idempotent": True}
        if not delivery.arrived_at_store_at or order.status not in {OrderStatus.READY_FOR_PICKUP, OrderStatus.WAITING_FOR_DRIVER}:
            raise HTTPException(409, "Cần đến quán và quán phải chuẩn bị xong món trước khi lấy hàng.")
        delivery.picked_up_at = utcnow()
        delivery.status = DeliveryStatus.PICKED_UP
        order.status = OrderStatus.DELIVERING
    audit.record(db, user.id, "DRIVER_STEP_CHANGED", "order", order.id, after={"step": step, "status": order.status.value})
    db.commit()
    return {"trip": trip_data(order), "idempotent": False}


def complete(db, user, order_id, *, cod_collected=False, proof_name=None):
    order, driver, delivery = owned_trip_locked(db, user, order_id)
    if order.status == OrderStatus.COMPLETED and delivery.settled_at:
        return {"trip": trip_data(order), "idempotent": True}
    if order.status not in {OrderStatus.DELIVERING, OrderStatus.PICKED_UP} or not delivery.picked_up_at or delivery.status not in {DeliveryStatus.PICKED_UP, DeliveryStatus.OUT_FOR_DELIVERY}:
        raise HTTPException(409, "Chỉ hoàn tất cuốc đã lấy hàng và đang giao.")
    payments = list(db.scalars(select(Payment).where(Payment.order_id == order.id).with_for_update().order_by(Payment.id)))
    unpaid_cod = order.payment_method == PaymentMethod.COD and order.payment_status == PaymentStatus.UNPAID
    if unpaid_cod:
        if not cod_collected:
            raise HTTPException(422, "Cần xác nhận cod_collected=true trước khi hoàn tất đơn COD.")
        if not payments or any(p.method != PaymentMethod.COD or p.status != PaymentStatus.UNPAID for p in payments) or sum((p.amount for p in payments), ZERO) != order.total_amount:
            raise HTTPException(409, "Giao dịch COD không khớp tổng đơn.")
    else:
        if order.payment_status != PaymentStatus.PAID or sum((p.amount for p in payments if p.status == PaymentStatus.PAID), ZERO) != order.total_amount:
            raise HTTPException(409, "Đơn trả trước chưa được xác nhận thanh toán đủ.")
        if not proof_name:
            raise HTTPException(422, "Đơn trả trước cần upload ảnh giao hàng ở trường proof.")
    owners = {user.id: WalletOwner.DRIVER, order.restaurant.owner_id: WalletOwner.RESTAURANT}
    wallets = wallets_for(db, owners)
    driver_wallet = wallets[user.id]
    release_reserve(driver_wallet, delivery)
    # Net income is credited once. For COD, collected cash is then settled by
    # debiting the total collected. Cash in hand + wallet change = net income.
    net = money(delivery.driver_net_earning)
    post(db, driver_wallet, order.id, WalletTxType.DELIVERY_EARNING, net, f"Thu nhập giao đơn {order.order_code}")
    if unpaid_cod:
        post(db, driver_wallet, order.id, WalletTxType.COD_DEDUCTION, -order.total_amount, f"Quyết toán tiền mặt COD {order.order_code}")
        delivery.cod_collected_amount = order.total_amount
        for payment in payments:
            payment.status, payment.paid_at = PaymentStatus.PAID, utcnow()
        order.payment_status = PaymentStatus.PAID
    merchant_net = money(order.subtotal_amount * (1 - order.restaurant_commission_rate))
    post(db, wallets[order.restaurant.owner_id], order.id, WalletTxType.RESTAURANT_PAYOUT,
         merchant_net, f"Doanh thu quán sau hoa hồng {order.order_code}")
    now = utcnow()
    order.status, order.delivered_at = OrderStatus.COMPLETED, now
    delivery.status, delivery.delivered_at, delivery.settled_at = DeliveryStatus.DELIVERED, now, now
    delivery.proof_image_url = proof_name
    driver.is_busy = db.scalar(select(Order.id).where(Order.driver_id == driver.id, Order.id != order.id, Order.status.not_in(TERMINAL)).limit(1)) is not None
    driver.wallet_balance = driver_wallet.balance  # legacy denormalized field, synchronized here
    audit.record(db, user.id, "DELIVERY_COMPLETED", "order", order.id,
                 after={"driver_id": driver.id, "net_earning": number(net), "cod_collected": number(delivery.cod_collected_amount),
                        "merchant_payout": number(merchant_net)})
    db.commit()
    return {"trip": trip_data(order), "idempotent": False}
