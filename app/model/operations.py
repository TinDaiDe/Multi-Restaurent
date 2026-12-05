"""Dispatch offers, audit trail and platform fee configuration (migration 006)."""

from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.model.database import Base
from app.model.entities import utcnow


class DriverOffer(Base):
    __tablename__ = "driver_offers"
    __table_args__ = (
        UniqueConstraint("order_id", "driver_id", name="uq_driver_offer_order_driver"),
        CheckConstraint(
            "status IN ('OFFERED','ACCEPTED','DECLINED','EXPIRED','CANCELLED')",
            name="driver_offer_status",
        ),
        Index("idx_driver_offers_driver_status", "driver_id", "status"),
    )
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    order_id = Column(
        BigInteger,
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    driver_id = Column(
        BigInteger, ForeignKey("drivers.id", ondelete="CASCADE"), nullable=False
    )
    status = Column(String(12), nullable=False, default="OFFERED")
    expires_at = Column(DateTime(timezone=True), nullable=False)
    dispatch_generation = Column(Integer, nullable=False, default=0)
    responded_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    actor_id = Column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    action = Column(String(60), nullable=False, index=True)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(String(64), nullable=False)
    before = Column(JSONB, nullable=True)
    after = Column(JSONB, nullable=True)
    reason = Column(String(255), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )


class FeeSettings(Base):
    __tablename__ = "platform_fee_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton_fee_settings"),
        CheckConstraint(
            "base_fee >= 0 AND base_distance_km > 0 AND per_km_fee >= 0 AND night_surcharge >= 0",
            name="fee_nonnegative",
        ),
        CheckConstraint(
            "restaurant_commission_rate BETWEEN 0 AND 1 AND driver_commission_rate BETWEEN 0 AND 1",
            name="fee_commission_range",
        ),
        CheckConstraint(
            "night_start_hour BETWEEN 0 AND 23 AND night_end_hour BETWEEN 0 AND 23 AND night_start_hour <> night_end_hour",
            name="fee_night_hours",
        ),
    )
    id = Column(Integer, primary_key=True, default=1)
    version = Column(Integer, nullable=False, default=1)
    base_fee = Column(Numeric(12, 2), nullable=False, default=Decimal("15000"))
    base_distance_km = Column(Numeric(6, 2), nullable=False, default=Decimal("2"))
    per_km_fee = Column(Numeric(12, 2), nullable=False, default=Decimal("5000"))
    night_surcharge = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    night_start_hour = Column(Integer, nullable=False, default=22)
    night_end_hour = Column(Integer, nullable=False, default=6)
    restaurant_commission_rate = Column(
        Numeric(5, 4), nullable=False, default=Decimal("0.15")
    )
    driver_commission_rate = Column(
        Numeric(5, 4), nullable=False, default=Decimal("0.10")
    )
    updated_by = Column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"
    __table_args__ = (
        CheckConstraint(
            "token_type IN ('ACCESS', 'REFRESH')", name="revoked_token_type"
        ),
        Index("idx_revoked_tokens_user_id", "user_id"),
        Index("idx_revoked_tokens_expires_at", "expires_at"),
    )
    jti = Column(String(64), primary_key=True)
    user_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_type = Column(String(16), nullable=False, default="ACCESS")
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class UploadedFile(Base):
    __tablename__ = "uploaded_files"
    __table_args__ = (
        CheckConstraint(
            "category IN ('dish', 'restaurant', 'document', 'avatar', 'general')",
            name="upload_category_check",
        ),
        CheckConstraint("size_bytes > 0", name="uploaded_files_size_bytes_check"),
        Index("idx_uploaded_files_uploader", "uploader_id"),
    )
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    uploader_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category = Column(String(32), nullable=False, default="general")
    filename = Column(String(120), nullable=False, unique=True)
    content_type = Column(String(64), nullable=False, default="image/jpeg")
    size_bytes = Column(Integer, nullable=False)
    public_url = Column(String(500), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class DriverLocationLog(Base):
    """Lịch sử tọa độ GPS của tài xế theo thời gian thực và theo từng chuyến giao hàng."""

    __tablename__ = "driver_location_logs"
    __table_args__ = (
        Index("idx_driver_location_logs_driver_time", "driver_id", "recorded_at"),
        Index("idx_driver_location_logs_order_time", "order_id", "recorded_at"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    driver_id = Column(
        BigInteger, ForeignKey("drivers.id", ondelete="CASCADE"), nullable=False
    )
    order_id = Column(
        BigInteger, ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    latitude = Column(Numeric(10, 7), nullable=False)
    longitude = Column(Numeric(10, 7), nullable=False)
    heading = Column(Numeric(6, 2), nullable=True)
    speed_kmh = Column(Numeric(6, 2), nullable=True)
    accuracy_m = Column(Numeric(8, 2), nullable=True)
    is_anomaly = Column(Boolean, nullable=False, default=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class SystemConfig(Base):
    """Tham số cấu hình điều phối không gian & vận hành (Mục 4.5.1)."""

    __tablename__ = "system_configs"

    key = Column(String(64), primary_key=True)
    value = Column(String(120), nullable=False)
    unit = Column(String(32), nullable=True)
    description = Column(String(300), nullable=True)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class OrderReview(Base):
    """Đánh giá chất lượng nhà hàng & tài xế sau khi hoàn tất đơn (migration 010)."""

    __tablename__ = "order_reviews"
    __table_args__ = (
        CheckConstraint(
            "restaurant_rating BETWEEN 1 AND 5", name="ck_review_restaurant_rating"
        ),
        CheckConstraint(
            "driver_rating IS NULL OR (driver_rating BETWEEN 1 AND 5)",
            name="ck_review_driver_rating",
        ),
        Index("idx_order_reviews_restaurant_time", "restaurant_id", "created_at"),
        Index("idx_order_reviews_driver_time", "driver_id", "created_at"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    order_id = Column(
        BigInteger,
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    customer_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    restaurant_id = Column(
        BigInteger, ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    driver_id = Column(
        BigInteger, ForeignKey("drivers.id", ondelete="SET NULL"), nullable=True
    )
    restaurant_rating = Column(SmallInteger, nullable=False)
    driver_rating = Column(SmallInteger, nullable=True)
    comment = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class LoginAttempt(Base):
    """Theo dõi số lần đăng nhập sai liên tiếp để khóa tạm (MAX_LOGIN_ATTEMPTS)."""

    __tablename__ = "login_attempts"
    __table_args__ = (
        CheckConstraint("failed_count >= 0", name="ck_login_attempts_nonneg"),
    )

    identifier = Column(String(160), primary_key=True)
    failed_count = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class PaymentIntent(Base):
    __tablename__ = "payment_intents"
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    method = Column(String(16), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_order_id = Column(
        BigInteger, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True
    )


class OtpVerification(Base):
    """Stores time-limited 6-digit phone OTP codes for registration and password reset."""

    __tablename__ = "otp_verifications"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('REGISTER', 'RESET_PASSWORD', 'CHANGE_PHONE')",
            name="ck_otp_purpose",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_otp_attempts_nonneg"),
        Index(
            "idx_otp_phone_purpose",
            "phone_number",
            "purpose",
            "is_used",
            "expires_at",
        ),
        Index("idx_otp_ip_created", "ip_digest", "created_at"),
    )

    otp_id = Column(BigInteger, primary_key=True, autoincrement=True)
    phone_number = Column(String(20), nullable=False)
    otp_code = Column(String(6), nullable=False)
    purpose = Column(String(20), nullable=False)
    ip_digest = Column(String(64), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    is_used = Column(Boolean, nullable=False, default=False)
    attempt_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class VerificationDocument(Base):
    """Stores partner KYC documents uploaded during registration or offline onboarding."""

    __tablename__ = "verification_documents"
    __table_args__ = (
        CheckConstraint(
            "doc_type IN ('CCCD_FRONT','CCCD_BACK','CCCD','DRIVER_LICENSE','VEHICLE_REG','BUSINESS_LICENSE','FOOD_SAFETY_CERT','STORE_PHOTO')",
            name="ck_verification_doc_type",
        ),
        CheckConstraint(
            "review_status IN ('PENDING','APPROVED','REJECTED')",
            name="ck_verification_review_status",
        ),
        CheckConstraint("size_bytes > 0", name="ck_verification_size_positive"),
        Index("idx_verification_docs_user_status", "user_id", "review_status"),
    )

    doc_id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    doc_type = Column(String(30), nullable=False)
    file_path = Column(String(500), nullable=False)
    mime_type = Column(String(100), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    digest = Column(String(64), nullable=True)
    review_status = Column(String(20), nullable=False, default="PENDING")
    reject_reason = Column(Text, nullable=True)
    reviewed_by = Column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
