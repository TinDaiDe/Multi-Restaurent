"""Atomic cancellation used by customer, merchant, admin and expiry worker.
Lock order: Order -> driver User -> Driver -> Delivery -> Payment -> Voucher -> Wallet.
Wallet locks are sorted by user ID. Notifications are published only after commit.
"""

from decimal import Decimal
from datetime import timezone
from fastapi import HTTPException
from sqlalchemy import func, select, update
from app.model.entities import (
    Delivery,
    DeliveryStatus,
    Driver,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
    User,
    WalletOwner,
    WalletTxType,
    utcnow,
)
from app.model.operations import DriverOffer
from app.services import audit
from app.services.customer import TERMINAL, customer_status, number
from app.services.driver import locked_order
from app.services.finance import (
    has_unreleased_reserve,
    post,
    release_reserve,
    wallets_for,
)
from app.services.vouchers import release_voucher_usage
from app.services.order_events import OrderEvents

ZERO = Decimal("0.00")


def cancel_order(
    db,
    actor,
    order_id,
    reason,
    *,
    target=OrderStatus.CANCELLED,
    action="ADMIN_ORDER_CANCELLED",
    customer_id=None,
    pending_only=False,
    expires_before=None,
):
    order = locked_order(db, order_id)
    if customer_id is not None and order.customer_id != customer_id:
        raise HTTPException(404, "Không tìm thấy đơn hàng.")
    if customer_id is not None and order.status == OrderStatus.REJECTED:
        raise HTTPException(409, "Đơn đã bị quán từ chối.")
    if order.status in {OrderStatus.CANCELLED, OrderStatus.REJECTED}:
        return {
            "order_id": order.id,
            "status": customer_status(order.status),
            "idempotent": True,
            "refund_amount": number(
                db.scalar(
                    select(func.coalesce(func.sum(Payment.amount), 0)).where(
                        Payment.order_id == order.id,
                        Payment.status == PaymentStatus.REFUNDED,
                    )
                )
            ),
        }
    created_at = (
        order.created_at
        if order.created_at.tzinfo
        else order.created_at.replace(tzinfo=timezone.utc)
    )
    if pending_only and (
        order.status != OrderStatus.PENDING_CONFIRMATION
        or (expires_before is not None and created_at > expires_before)
    ):
        if expires_before is not None:
            return {"order_id": order.id, "idempotent": True, "skipped": True}
        raise HTTPException(409, "Quán đã xác nhận; không thể tự hủy đơn này.")
    if order.status == OrderStatus.COMPLETED:
        raise HTTPException(409, "Không hủy đơn đã giao thành công qua endpoint này.")
    driver = None
    if order.driver_id:
        driver_id = db.scalar(
            select(Driver.user_id).where(Driver.id == order.driver_id)
        )
        if driver_id:
            # Match lock order of driver operations; suspended drivers can still be released by admin.
            db.scalar(select(User).where(User.id == driver_id).with_for_update())
            driver = db.scalar(
                select(Driver)
                .where(Driver.id == order.driver_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
    delivery = db.scalar(
        select(Delivery).where(Delivery.order_id == order.id).with_for_update()
    )
    if delivery and (
        delivery.settled_at or delivery.status == DeliveryStatus.DELIVERED
    ):
        raise HTTPException(
            409, "Phiên giao hàng đã quyết toán; cần quy trình hoàn trả riêng."
        )
    payments = list(
        db.scalars(
            select(Payment)
            .where(Payment.order_id == order.id)
            .order_by(Payment.id)
            .with_for_update()
        )
    )
    paid = [p for p in payments if p.status == PaymentStatus.PAID]
    amount = sum((p.amount for p in paid), ZERO)
    if amount > order.total_amount or (
        order.payment_status == PaymentStatus.PAID and amount != order.total_amount
    ):
        raise HTTPException(
            409, "Dữ liệu thanh toán không khớp; cần đối soát trước khi hoàn ví."
        )
    owners = {}
    if amount > ZERO:
        owners[order.customer_id] = WalletOwner.CUSTOMER
    if driver and has_unreleased_reserve(delivery):
        owners[driver.user_id] = WalletOwner.DRIVER
    # Checkout takes Voucher before Wallet as well: never reverse these locks.
    release_voucher_usage(db, order.voucher_code)
    wallets = wallets_for(db, owners)
    if amount > ZERO:
        post(
            db,
            wallets[order.customer_id],
            order.id,
            WalletTxType.REFUND,
            amount,
            f"Hoàn ví khi hủy/từ chối đơn {order.order_code}",
        )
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
    order.status, order.cancelled_at, order.reject_or_cancel_reason = (
        target,
        utcnow(),
        reason,
    )
    if delivery:
        delivery.status = DeliveryStatus.FAILED
    if driver:
        other = db.scalar(
            select(Order.id)
            .where(
                Order.driver_id == driver.id,
                Order.id != order.id,
                Order.status.not_in(TERMINAL),
            )
            .limit(1)
        )
        driver.is_busy = other is not None
    db.execute(
        update(DriverOffer)
        .where(DriverOffer.order_id == order.id, DriverOffer.status == "OFFERED")
        .values(status="CANCELLED")
    )
    audit.record(
        db,
        actor.id,
        action,
        "order",
        order.id,
        before={"status": previous},
        after={
            "status": order.status.value,
            "refund_amount": number(amount),
            "refund_destination": "CUSTOMER_WALLET" if amount else None,
        },
        reason=reason,
    )
    db.commit()
    OrderEvents.cancelled(order, action)
    return {
        "order_id": order.id,
        "status": customer_status(order.status),
        "payment_status": order.payment_status.value,
        "refund_amount": number(amount),
        "refund_destination": "CUSTOMER_WALLET" if amount else None,
        "idempotent": False,
    }
