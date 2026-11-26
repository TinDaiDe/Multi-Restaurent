"""Persistent customer cart and server-controlled vouchers (migration 004)."""
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB

from app.model.database import Base


class CartItem(Base):
    __tablename__ = "customer_cart_items"
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 99", name="cart_quantity_range"),)
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    customer_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    dish_id = Column(BigInteger, ForeignKey("food_items.id", ondelete="CASCADE"), nullable=False)
    quantity = Column(Integer, nullable=False)
    selected_toppings = Column(JSONB, nullable=False, default=list)
    note = Column(String(255), nullable=False, default="")


class Voucher(Base):
    __tablename__ = "customer_vouchers"
    __table_args__ = (
        CheckConstraint("discount_type IN ('FIXED', 'PERCENT')", name="voucher_type"),
        CheckConstraint("amount > 0 AND (discount_type != 'PERCENT' OR amount <= 100)", name="voucher_amount"),
        CheckConstraint("min_subtotal >= 0 AND (max_discount IS NULL OR max_discount >= 0)", name="voucher_bounds"),
        CheckConstraint("used_count >= 0 AND (usage_limit IS NULL OR usage_limit >= 0)", name="voucher_usage"),
    )
    code = Column(String(50), primary_key=True)
    discount_type = Column(String(10), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    min_subtotal = Column(Numeric(12, 2), nullable=False, default=0)
    max_discount = Column(Numeric(12, 2), nullable=True)
    starts_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    usage_limit = Column(Integer, nullable=True)
    used_count = Column(Integer, nullable=False, default=0)
