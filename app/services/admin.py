"""Administrative interventions, reconciliation views and platform metrics."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, case, exists, func, or_, select, update

from app.model.entities import (Delivery, DeliveryStatus, Driver, Order, OrderStatus, Payment, PaymentStatus,
                                Restaurant, User, UserRole, UserStatus, WalletOwner, WalletTxType, utcnow)
from app.model.operations import AuditLog, DriverOffer
from app.services import audit, gps_hub
from app.services.auth import require_role
from app.services.customer import TERMINAL, customer_status, number
from app.services.driver import locked_delivery, locked_order
from app.services.fees import fees_data, get_fees, money
from app.services.finance import has_unreleased_reserve, post, release_reserve, wallets_for

ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
ZERO = Decimal("0.00")
ROLE_ALIASES = {"customer": UserRole.CUSTOMER, "merchant": UserRole.RESTAURANT_MANAGER,
                "restaurant_manager": UserRole.RESTAURANT_MANAGER, "driver": UserRole.DRIVER, "admin": UserRole.ADMIN}


def user_data(user):
    return {"id": user.id, "full_name": user.full_name, "email": user.email, "phone": user.phone,
            "role": user.role.value, "status": user.status.value, "is_verified": user.is_verified,
            "created_at": user.created_at.isoformat()}


def update_user_status(db, actor, user_id, payload):
    # This endpoint administers partners/customers; it cannot lock or approve admins.
    user = db.scalar(select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True))
    if not user:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    if user.role == UserRole.ADMIN or user.id == actor.id:
        raise HTTPException(409, "Không thay đổi trạng thái quản trị viên qua endpoint này.")
    status = UserStatus(payload.status)
    before = {"status": user.status.value, "is_verified": user.is_verified}
    driver = None
    restaurant = None
    if user.role == UserRole.DRIVER:
        driver = db.scalar(select(Driver).where(Driver.user_id == user.id).with_for_update())
        if status == UserStatus.ACTIVE and driver is None:
            raise HTTPException(409, "Tài xế chưa có hồ sơ để phê duyệt.")
    elif user.role == UserRole.RESTAURANT_MANAGER:
        restaurant = db.scalar(select(Restaurant).where(Restaurant.owner_id == user.id).with_for_update())
        if status == UserStatus.ACTIVE and restaurant is None:
            raise HTTPException(409, "Chủ quán chưa có hồ sơ nhà hàng để phê duyệt.")
    user.status = status
    user.is_verified = status == UserStatus.ACTIVE
    if driver and status != UserStatus.ACTIVE:
        driver.is_online = False
        db.execute(update(DriverOffer).where(DriverOffer.driver_id == driver.id, DriverOffer.status == "OFFERED").values(status="CANCELLED"))
    if restaurant:
        restaurant.is_active = status == UserStatus.ACTIVE
        if status != UserStatus.ACTIVE:
            restaurant.is_open = False
    audit.record(db, actor.id, "USER_STATUS_CHANGED", "user", user.id, before=before,
                 after={"status": user.status.value, "is_verified": user.is_verified}, reason=payload.reason)
    db.commit()
    return user_data(user)


def cancel_order(db, actor, order_id, reason):
    order = locked_order(db, order_id)
    if order.status in {OrderStatus.CANCELLED, OrderStatus.REJECTED}:
        return {"order_id": order.id, "status": customer_status(order.status), "idempotent": True,
                "refund_amount": number(db.scalar(select(func.coalesce(func.sum(Payment.amount), 0))
                                                 .where(Payment.order_id == order.id, Payment.status == PaymentStatus.REFUNDED)))}
    if order.status == OrderStatus.COMPLETED:
        raise HTTPException(409, "Không hủy đơn đã giao thành công qua endpoint này.")
    driver = None
    if order.driver_id:
        driver_id = db.scalar(select(Driver.user_id).where(Driver.id == order.driver_id))
        if driver_id:
            # Match lock order of driver operations; suspended drivers can still be released by admin.
            db.scalar(select(User).where(User.id == driver_id).with_for_update())
            driver = db.scalar(select(Driver).where(Driver.id == order.driver_id).with_for_update().execution_options(populate_existing=True))
    delivery = db.scalar(select(Delivery).where(Delivery.order_id == order.id).with_for_update())
    if delivery and (delivery.settled_at or delivery.status == DeliveryStatus.DELIVERED):
        raise HTTPException(409, "Phiên giao hàng đã quyết toán; cần quy trình hoàn trả riêng.")
    payments = list(db.scalars(select(Payment).where(Payment.order_id == order.id).order_by(Payment.id).with_for_update()))
    paid = [p for p in payments if p.status == PaymentStatus.PAID]
    amount = sum((p.amount for p in paid), ZERO)
    if amount > order.total_amount or (order.payment_status == PaymentStatus.PAID and amount != order.total_amount):
        raise HTTPException(409, "Dữ liệu thanh toán không khớp; cần đối soát trước khi hoàn ví.")
    owners = {}
    if amount > ZERO:
        owners[order.customer_id] = WalletOwner.CUSTOMER
    if driver and has_unreleased_reserve(delivery):
        owners[driver.user_id] = WalletOwner.DRIVER
    wallets = wallets_for(db, owners)
    if amount > ZERO:
        post(db, wallets[order.customer_id], order.id, WalletTxType.REFUND, amount,
             f"Hoàn ví do admin hủy đơn {order.order_code}")
        for payment in paid:
            payment.status, payment.refunded_at = PaymentStatus.REFUNDED, utcnow()
        order.payment_status = PaymentStatus.REFUNDED
    else:
        # Uncollected COD and pending payment attempts never create wallet money.
        for payment in payments:
            if payment.status == PaymentStatus.UNPAID:
                payment.status = PaymentStatus.FAILED
        if order.payment_status == PaymentStatus.UNPAID:
            order.payment_status = PaymentStatus.FAILED
    if driver and has_unreleased_reserve(delivery):
        release_reserve(wallets[driver.user_id], delivery)
    previous = order.status.value
    order.status, order.cancelled_at, order.reject_or_cancel_reason = OrderStatus.CANCELLED, utcnow(), reason
    if delivery:
        delivery.status = DeliveryStatus.FAILED
    if driver:
        other = db.scalar(select(Order.id).where(Order.driver_id == driver.id, Order.id != order.id, Order.status.not_in(TERMINAL)).limit(1))
        driver.is_busy = other is not None
    db.execute(update(DriverOffer).where(DriverOffer.order_id == order.id, DriverOffer.status == "OFFERED").values(status="CANCELLED"))
    audit.record(db, actor.id, "ADMIN_ORDER_CANCELLED", "order", order.id, before={"status": previous},
                 after={"status": order.status.value, "refund_amount": number(amount), "refund_destination": "CUSTOMER_WALLET" if amount else None}, reason=reason)
    db.commit()
    gps_hub.notify_order(order.id)
    gps_hub.broadcast_admin_sync({"event": "ADMIN_ORDER_CANCELLED", "order_id": order.id, "order_code": order.order_code})
    return {"order_id": order.id, "status": "CANCELLED", "payment_status": order.payment_status.value,
            "refund_amount": number(amount), "refund_destination": "CUSTOMER_WALLET" if amount else None, "idempotent": False}


def incident_predicates(delay_minutes, unassigned_minutes):
    now = utcnow()
    available = {OrderStatus.CONFIRMED, OrderStatus.PREPARING, OrderStatus.READY_FOR_PICKUP, OrderStatus.WAITING_FOR_DRIVER}
    all_declined = and_(Order.status.in_(available), Order.driver_id.is_(None),
                        exists(select(DriverOffer.id).where(DriverOffer.order_id == Order.id)),
                        ~exists(select(DriverOffer.id).where(DriverOffer.order_id == Order.id,
                                   or_(DriverOffer.status == "ACCEPTED", and_(DriverOffer.status == "OFFERED", DriverOffer.expires_at > now)))))
    return {
        "CANCELLED": Order.status.in_({OrderStatus.CANCELLED, OrderStatus.REJECTED}),
        "UNASSIGNED": and_(Order.status.in_(available), Order.driver_id.is_(None),
                           Order.updated_at <= now - timedelta(minutes=unassigned_minutes)),
        "DELAYED": and_(Order.status.not_in(TERMINAL), Order.created_at <= now - timedelta(minutes=delay_minutes)),
        "NO_DRIVER_ACCEPTED": all_declined,
    }


def update_fees(db, actor, payload):
    config = get_fees(db, lock=True)
    if payload.version != config.version:
        raise HTTPException(409, "Cấu hình đã thay đổi; tải lại version mới trước khi cập nhật.")
    before = fees_data(config)
    for key, value in payload.model_dump(exclude={"version"}).items():
        setattr(config, key, value)
    config.version += 1
    config.updated_by, config.updated_at = actor.id, utcnow()
    audit.record(db, actor.id, "FEE_SETTINGS_CHANGED", "fee_settings", 1, before=before, after=fees_data(config))
    db.commit()
    return fees_data(config)


def date_window(start_date, end_date):
    if start_date > end_date:
        raise HTTPException(422, "from_date phải trước hoặc bằng to_date.")
    if (end_date - start_date).days > 366:
        raise HTTPException(422, "Khoảng thời gian tối đa 367 ngày.")
    if end_date == date.max:
        raise HTTPException(422, "to_date vượt giới hạn ngày được hỗ trợ.")
    start = datetime.combine(start_date, time.min, ZONE).astimezone(timezone.utc)
    end = datetime.combine(end_date + timedelta(days=1), time.min, ZONE).astimezone(timezone.utc)
    return start, end


def overview(db, start_date, end_date):
    start, end = date_window(start_date, end_date)
    selected = [Order.created_at >= start, Order.created_at < end]
    total, completed, cancelled = db.execute(select(func.count(Order.id),
        func.count(Order.id).filter(Order.status == OrderStatus.COMPLETED),
        func.count(Order.id).filter(Order.status.in_({OrderStatus.CANCELLED, OrderStatus.REJECTED}))).where(*selected)).one()
    sums = db.execute(select(func.coalesce(func.sum(Order.subtotal_amount), 0),
                             func.coalesce(func.sum(Order.total_amount), 0),
                             func.coalesce(func.sum(Order.subtotal_amount - func.round(Order.subtotal_amount * (1 - Order.restaurant_commission_rate), 2)), 0),
                             func.coalesce(func.sum(Order.delivery_fee - func.round(Order.delivery_fee * (1 - Order.driver_commission_rate), 2)), 0),
                             func.coalesce(func.sum(Order.discount_amount), 0))
                      .where(*selected, Order.status == OrderStatus.COMPLETED)).one()
    gmv, collected, merchant_fees, driver_fees, discounts = map(money, sums)
    return {"from_date": start_date.isoformat(), "to_date": end_date.isoformat(), "timezone": "Asia/Ho_Chi_Minh",
            "cohort": "order_created_at", "total_orders": total, "completed_orders": completed, "cancelled_orders": cancelled,
            "completion_rate": round(completed / total, 4) if total else 0,
            "gmv": number(gmv), "transaction_amount": number(collected),
            "restaurant_commission_revenue": number(merchant_fees), "driver_commission_revenue": number(driver_fees),
            "platform_fee_revenue": number(merchant_fees + driver_fees), "voucher_subsidy": number(discounts),
            "net_fee_after_vouchers": number(merchant_fees + driver_fees - discounts), "currency": "VND"}
