"""Locked wallet postings. Callers commit once with the order state transition."""

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.model.entities import (
    Wallet,
    WalletOwner,
    WalletTransaction,
    WalletTxType,
    utcnow,
)
from app.services.fees import money

ZERO = Decimal("0.00")


def wallets_for(db, owners):
    """Create missing wallets and lock in stable user-ID order to avoid deadlocks."""
    result = {}
    for user_id, owner_type in sorted(owners.items()):
        db.execute(
            insert(Wallet)
            .values(
                user_id=user_id,
                owner_type=owner_type,
                balance=0,
                locked_balance=0,
                min_required_balance=0,
            )
            .on_conflict_do_nothing(index_elements=[Wallet.user_id])
        )
        wallet = db.scalar(
            select(Wallet)
            .where(Wallet.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if wallet.owner_type != owner_type:
            raise HTTPException(409, "Loại chủ sở hữu ví không khớp tài khoản.")
        result[user_id] = wallet
    return result


def post(db, wallet, order_id, tx_type, amount, description):
    amount = money(amount)
    before = wallet.balance
    after = money(before + amount)
    if after < ZERO:
        raise HTTPException(409, "Số dư ví không đủ để quyết toán.")
    wallet.balance = after
    if wallet.owner_type == WalletOwner.DRIVER:
        wallet.is_locked_for_dispatch = (
            wallet.balance - wallet.locked_balance < wallet.min_required_balance
        )
    db.add(
        WalletTransaction(
            wallet_id=wallet.id,
            order_id=order_id,
            tx_type=tx_type,
            amount=amount,
            balance_before=before,
            balance_after=after,
            description=description,
        )
    )
    return after


def cod_reserve(order, net_earning):
    from app.model.entities import PaymentMethod, PaymentStatus

    if (
        order.payment_method == PaymentMethod.COD
        and order.payment_status == PaymentStatus.UNPAID
    ):
        return max(ZERO, money(order.total_amount - net_earning))
    return ZERO


def has_unreleased_reserve(delivery):
    """True when a COD reserve is held and has not yet been released (preserving R_saved)."""
    return bool(
        delivery
        and delivery.cod_reserved_amount
        and delivery.cod_reserved_amount > ZERO
        and delivery.cod_reserve_released_at is None
    )


def release_reserve(wallet, delivery):
    if not has_unreleased_reserve(delivery):
        return ZERO
    if delivery.cod_reserved_amount > wallet.locked_balance:
        raise HTTPException(409, "Tiền giữ chỗ COD không khớp số dư khóa của ví.")
    released = delivery.cod_reserved_amount
    wallet.locked_balance -= released
    wallet.is_locked_for_dispatch = (
        wallet.balance - wallet.locked_balance < wallet.min_required_balance
    )
    delivery.cod_reserve_released_at = utcnow()
    return released
