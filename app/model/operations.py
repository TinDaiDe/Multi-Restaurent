"""Dispatch offers, audit trail and platform fee configuration (migration 006)."""
from decimal import Decimal

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Column, DateTime,
                        ForeignKey, Index, Integer, Numeric, String, UniqueConstraint)
from sqlalchemy.dialects.postgresql import JSONB

from app.model.database import Base
from app.model.entities import utcnow


class DriverOffer(Base):
    __tablename__ = "driver_offers"
    __table_args__ = (
        UniqueConstraint("order_id", "driver_id", name="uq_driver_offer_order_driver"),
        CheckConstraint("status IN ('OFFERED','ACCEPTED','DECLINED','EXPIRED','CANCELLED')", name="driver_offer_status"),
        Index("idx_driver_offers_driver_status", "driver_id", "status"),
    )
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    order_id = Column(BigInteger, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    driver_id = Column(BigInteger, ForeignKey("drivers.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(12), nullable=False, default="OFFERED")
    expires_at = Column(DateTime(timezone=True), nullable=False)
    responded_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    actor_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    action = Column(String(60), nullable=False, index=True)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(String(64), nullable=False)
    before = Column(JSONB, nullable=True)
    after = Column(JSONB, nullable=True)
    reason = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class FeeSettings(Base):
    __tablename__ = "platform_fee_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton_fee_settings"),
        CheckConstraint("base_fee >= 0 AND base_distance_km > 0 AND per_km_fee >= 0 AND night_surcharge >= 0", name="fee_nonnegative"),
        CheckConstraint("restaurant_commission_rate BETWEEN 0 AND 1 AND driver_commission_rate BETWEEN 0 AND 1", name="fee_commission_range"),
        CheckConstraint("night_start_hour BETWEEN 0 AND 23 AND night_end_hour BETWEEN 0 AND 23 AND night_start_hour <> night_end_hour", name="fee_night_hours"),
    )
    id = Column(Integer, primary_key=True, default=1)
    version = Column(Integer, nullable=False, default=1)
    base_fee = Column(Numeric(12, 2), nullable=False, default=Decimal("15000"))
    base_distance_km = Column(Numeric(6, 2), nullable=False, default=Decimal("2"))
    per_km_fee = Column(Numeric(12, 2), nullable=False, default=Decimal("5000"))
    night_surcharge = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    night_start_hour = Column(Integer, nullable=False, default=22)
    night_end_hour = Column(Integer, nullable=False, default=6)
    restaurant_commission_rate = Column(Numeric(5, 4), nullable=False, default=Decimal("0.15"))
    driver_commission_rate = Column(Numeric(5, 4), nullable=False, default=Decimal("0.10"))
    updated_by = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"
    __table_args__ = (
        CheckConstraint("token_type IN ('ACCESS', 'REFRESH')", name="revoked_token_type"),
        Index("idx_revoked_tokens_user_id", "user_id"),
        Index("idx_revoked_tokens_expires_at", "expires_at"),
    )
    jti = Column(String(64), primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_type = Column(String(16), nullable=False, default="ACCESS")
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class UploadedFile(Base):
    __tablename__ = "uploaded_files"
    __table_args__ = (
        CheckConstraint("category IN ('dish', 'restaurant', 'document', 'avatar', 'general')", name="upload_category_check"),
        CheckConstraint("size_bytes > 0", name="uploaded_files_size_bytes_check"),
        Index("idx_uploaded_files_uploader", "uploader_id"),
    )
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    uploader_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    category = Column(String(32), nullable=False, default="general")
    filename = Column(String(120), nullable=False, unique=True)
    content_type = Column(String(64), nullable=False, default="image/jpeg")
    size_bytes = Column(Integer, nullable=False)
    public_url = Column(String(500), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
