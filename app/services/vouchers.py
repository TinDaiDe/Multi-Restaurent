"""Voucher reservations share the order transaction; callers lock the order first."""

from sqlalchemy import select
from app.model.customer import Voucher


def release_voucher_usage(db, code):
    if not code:
        return
    voucher = db.scalar(
        select(Voucher)
        .where(Voucher.code == code)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if voucher:
        voucher.used_count = max(0, voucher.used_count - 1)
