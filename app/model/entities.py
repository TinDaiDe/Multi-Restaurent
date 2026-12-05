"""Khai báo các ORM Models (SQLAlchemy) tương ứng với Database Schema & ERD.

Định nghĩa toàn bộ 11 lớp thực thể lõi và giao dịch vận hành:
- Thực thể lõi: User, Restaurant, Driver, Menu, FoodItem
- Thực thể giao dịch & vận hành: Order, OrderItem, Delivery, Payment, Wallet, WalletTransaction
ánh xạ trực tiếp tới các bảng dữ liệu trong PostgreSQL + PostGIS.
"""

from datetime import datetime, time, timezone
from decimal import Decimal
from enum import Enum as PyEnum
from typing import List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    Enum,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from geoalchemy2 import Geometry

from app.model.database import Base


def utcnow():
    return datetime.now(timezone.utc)


# =============================================================================
# ENUMS (Định nghĩa kiểu ENUM PostgreSQL)
# =============================================================================
class UserRole(str, PyEnum):
    CUSTOMER = "CUSTOMER"
    RESTAURANT_MANAGER = "RESTAURANT_MANAGER"
    DRIVER = "DRIVER"
    ADMIN = "ADMIN"


class UserStatus(str, PyEnum):
    ACTIVE = "ACTIVE"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    SUSPENDED = "SUSPENDED"
    UNVERIFIED = "UNVERIFIED"
    REJECTED = "REJECTED"


class VehicleType(str, PyEnum):
    MOTORBIKE = "MOTORBIKE"
    ELECTRIC_SCOOTER = "ELECTRIC_SCOOTER"
    BICYCLE = "BICYCLE"
    CAR = "CAR"


class OrderStatus(str, PyEnum):
    PENDING_CONFIRMATION = "PENDING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    PREPARING = "PREPARING"
    READY_FOR_PICKUP = "READY_FOR_PICKUP"
    WAITING_FOR_DRIVER = "WAITING_FOR_DRIVER"
    PICKED_UP = "PICKED_UP"
    DELIVERING = "DELIVERING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class PaymentMethod(str, PyEnum):
    COD = "COD"
    VNPAY = "VNPAY"
    MOMO = "MOMO"
    WALLET = "WALLET"


class PaymentStatus(str, PyEnum):
    UNPAID = "UNPAID"
    PAID = "PAID"
    REFUNDED = "REFUNDED"
    FAILED = "FAILED"


class DeliveryStatus(str, PyEnum):
    BROADCASTING = "BROADCASTING"
    ASSIGNED = "ASSIGNED"
    PICKED_UP = "PICKED_UP"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


class WalletOwner(str, PyEnum):
    DRIVER = "DRIVER"
    RESTAURANT = "RESTAURANT"
    CUSTOMER = "CUSTOMER"


class WalletTxType(str, PyEnum):
    TOPUP = "TOPUP"
    WITHDRAW = "WITHDRAW"
    COD_DEDUCTION = "COD_DEDUCTION"
    DELIVERY_EARNING = "DELIVERY_EARNING"
    RESTAURANT_PAYOUT = "RESTAURANT_PAYOUT"
    REFUND = "REFUND"


# =============================================================================
# MODELS THỰC THỂ LÕI (CORE ENTITIES)
# =============================================================================
class User(Base):
    """Bảng USERS: Quản lý tài khoản toàn hệ thống và phân quyền RBAC."""

    __tablename__ = "users"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    full_name = Column(String(150), nullable=False)
    email = Column(String(255), nullable=True, unique=True, index=True)
    phone = Column(String(20), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(
        Enum(UserRole, name="user_role_enum", native_enum=True),
        nullable=False,
        default=UserRole.CUSTOMER,
        index=True,
    )
    status = Column(
        Enum(UserStatus, name="user_status_enum", native_enum=True),
        nullable=False,
        default=UserStatus.ACTIVE,
        index=True,
    )
    avatar_url = Column(String(500), nullable=True)
    delivery_addresses = Column(JSONB, nullable=False, default=list)
    is_verified = Column(Boolean, nullable=False, default=False)
    phone_verified_at = Column(DateTime(timezone=True), nullable=True)
    session_version = Column(Integer, nullable=False, default=0, server_default="0")
    created_by_admin_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reject_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # Relationships
    restaurant = relationship(
        "Restaurant",
        back_populates="owner",
        uselist=False,
        cascade="all, delete-orphan",
    )
    driver_profile = relationship(
        "Driver", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    orders = relationship(
        "Order", foreign_keys="[Order.customer_id]", back_populates="customer"
    )
    wallet = relationship(
        "Wallet", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    payments = relationship("Payment", back_populates="payer")

    def __repr__(self) -> str:
        return f"<User id={self.id} email='{self.email}' role='{self.role.value}'>"


class Restaurant(Base):
    """Bảng RESTAURANTS: Thông tin nhà hàng, giờ mở cửa & tọa độ địa lý PostGIS."""

    __tablename__ = "restaurants"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    owner_id = Column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    name = Column(String(200), nullable=False)
    slug = Column(String(250), nullable=False, unique=True, index=True)
    phone = Column(String(20), nullable=False)
    address = Column(String(300), nullable=False)
    latitude = Column(Numeric(10, 7), nullable=False)
    longitude = Column(Numeric(10, 7), nullable=False)
    max_delivery_radius_km = Column(Float, nullable=False, default=15.0)
    opening_time = Column(Time, nullable=False, default=time(7, 0))
    closing_time = Column(Time, nullable=False, default=time(21, 30))
    is_active = Column(Boolean, nullable=False, default=True)
    is_open = Column(Boolean, nullable=False, default=True)
    prep_time_minutes = Column(Integer, nullable=False, default=15)
    rating_avg = Column(Numeric(3, 2), nullable=False, default=Decimal("5.00"))
    rating_count = Column(Integer, nullable=False, default=0)
    avatar_url = Column(String(500), nullable=True)
    banner_url = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # PostGIS Point (SRID 4326)
    geom = Column(
        Geometry(geometry_type="POINT", srid=4326),
        Computed("ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)", persisted=True),
    )

    # Relationships
    owner = relationship("User", back_populates="restaurant")
    menus = relationship(
        "Menu", back_populates="restaurant", cascade="all, delete-orphan"
    )
    food_items = relationship(
        "FoodItem", back_populates="restaurant", cascade="all, delete-orphan"
    )
    orders = relationship("Order", back_populates="restaurant")

    def __repr__(self) -> str:
        return f"<Restaurant id={self.id} name='{self.name}' is_open={self.is_open}>"


class Driver(Base):
    """Bảng DRIVERS: Thông tin tài xế, phương tiện, tọa độ trực tiếp và trạng thái."""

    __tablename__ = "drivers"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    vehicle_type = Column(
        Enum(VehicleType, name="vehicle_type_enum", native_enum=True),
        nullable=False,
        default=VehicleType.MOTORBIKE,
    )
    license_plate = Column(String(20), nullable=False)
    is_online = Column(Boolean, nullable=False, default=False, index=True)
    is_busy = Column(Boolean, nullable=False, default=False, index=True)
    current_latitude = Column(Numeric(10, 7), nullable=True)
    current_longitude = Column(Numeric(10, 7), nullable=True)
    rating_avg = Column(Numeric(3, 2), nullable=False, default=Decimal("5.00"))
    rating_count = Column(Integer, nullable=False, default=0)
    wallet_balance = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    last_active_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # PostGIS Point (SRID 4326)
    geom = Column(
        Geometry(geometry_type="POINT", srid=4326),
        Computed(
            "CASE WHEN current_longitude IS NOT NULL AND current_latitude IS NOT NULL THEN ST_SetSRID(ST_MakePoint(current_longitude, current_latitude), 4326) ELSE NULL END",
            persisted=True,
        ),
    )

    # Relationships
    user = relationship("User", back_populates="driver_profile")
    orders = relationship("Order", back_populates="driver")
    deliveries = relationship("Delivery", back_populates="driver")

    def __repr__(self) -> str:
        return f"<Driver id={self.id} plate='{self.license_plate}' online={self.is_online}>"


class Menu(Base):
    """Bảng MENUS: Danh mục thực đơn của từng nhà hàng."""

    __tablename__ = "menus"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    restaurant_id = Column(
        BigInteger,
        ForeignKey("restaurants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(150), nullable=False)
    description = Column(String(500), nullable=True)
    display_order = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # Relationships
    restaurant = relationship("Restaurant", back_populates="menus")
    food_items = relationship(
        "FoodItem", back_populates="menu", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return (
            f"<Menu id={self.id} name='{self.name}' restaurant_id={self.restaurant_id}>"
        )


class FoodItem(Base):
    """Bảng FOOD_ITEMS: Từng món ăn chi tiết, giá tiền, trạng thái còn/hết hàng."""

    __tablename__ = "food_items"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    restaurant_id = Column(
        BigInteger,
        ForeignKey("restaurants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    menu_id = Column(
        BigInteger,
        ForeignKey("menus.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    base_price = Column(Numeric(12, 2), nullable=False)
    discount_price = Column(Numeric(12, 2), nullable=True)
    image_url = Column(String(500), nullable=True)
    is_available = Column(Boolean, nullable=False, default=True, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    prep_time_minutes = Column(Integer, nullable=False, default=15)
    options_schema = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # Relationships
    restaurant = relationship("Restaurant", back_populates="food_items")
    menu = relationship("Menu", back_populates="food_items")
    order_items = relationship("OrderItem", back_populates="food_item")

    def __repr__(self) -> str:
        return f"<FoodItem id={self.id} name='{self.name}' price={self.base_price} is_available={self.is_available}>"


# =============================================================================
# MODELS GIAO DỊCH & VẬN HÀNH (TRANSACTIONS & OPERATIONS)
# =============================================================================
class Order(Base):
    """Bảng ORDERS: Đơn đặt hàng và quản lý máy trạng thái (Order Lifecycle State Machine)."""

    __tablename__ = "orders"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    order_code = Column(String(32), nullable=False, unique=True, index=True)
    customer_id = Column(
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    restaurant_id = Column(
        BigInteger,
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    driver_id = Column(
        BigInteger,
        ForeignKey("drivers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status = Column(
        Enum(OrderStatus, name="order_status_enum", native_enum=True),
        nullable=False,
        default=OrderStatus.PENDING_CONFIRMATION,
        index=True,
    )
    payment_method = Column(
        Enum(PaymentMethod, name="payment_method_enum", native_enum=True),
        nullable=False,
        default=PaymentMethod.COD,
    )
    payment_status = Column(
        Enum(PaymentStatus, name="payment_status_enum", native_enum=True),
        nullable=False,
        default=PaymentStatus.UNPAID,
    )
    subtotal_amount = Column(Numeric(12, 2), nullable=False)
    delivery_fee = Column(Numeric(12, 2), nullable=False, default=Decimal("15000.00"))
    discount_amount = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    total_amount = Column(Numeric(12, 2), nullable=False)
    restaurant_commission_rate = Column(
        Numeric(5, 4), nullable=False, default=Decimal("0.1500")
    )
    driver_commission_rate = Column(
        Numeric(5, 4), nullable=False, default=Decimal("0.1000")
    )
    delivery_address = Column(String(350), nullable=False)
    recipient_name = Column(String(150), nullable=True)
    recipient_phone = Column(String(20), nullable=True)
    dispatch_radius_km = Column(Numeric(6, 2), nullable=True)
    dispatch_generation = Column(Integer, nullable=False, default=0)
    driver_bonus = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    delivery_latitude = Column(Numeric(10, 7), nullable=False)
    delivery_longitude = Column(Numeric(10, 7), nullable=False)
    customer_note = Column(Text, nullable=True)
    voucher_code = Column(String(50), nullable=True)
    reject_or_cancel_reason = Column(String(255), nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    prepared_at = Column(DateTime(timezone=True), nullable=True)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # PostGIS Point (SRID 4326)
    delivery_geom = Column(
        Geometry(geometry_type="POINT", srid=4326),
        Computed(
            "ST_SetSRID(ST_MakePoint(delivery_longitude, delivery_latitude), 4326)",
            persisted=True,
        ),
    )

    # Relationships
    customer = relationship("User", foreign_keys=[customer_id], back_populates="orders")
    restaurant = relationship("Restaurant", back_populates="orders")
    driver = relationship("Driver", back_populates="orders")
    items = relationship(
        "OrderItem", back_populates="order", cascade="all, delete-orphan"
    )
    delivery = relationship(
        "Delivery", back_populates="order", uselist=False, cascade="all, delete-orphan"
    )
    payments = relationship(
        "Payment", back_populates="order", cascade="all, delete-orphan"
    )
    wallet_transactions = relationship("WalletTransaction", back_populates="order")

    def __repr__(self) -> str:
        return f"<Order id={self.id} code='{self.order_code}' status='{self.status.value}' total={self.total_amount}>"


class OrderItem(Base):
    """Bảng ORDER_ITEMS: Chi tiết từng món ăn trong đơn hàng."""

    __tablename__ = "order_items"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    order_id = Column(
        BigInteger,
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    food_item_id = Column(
        BigInteger, ForeignKey("food_items.id", ondelete="RESTRICT"), nullable=False
    )
    item_name_snapshot = Column(String(200), nullable=False)
    unit_price = Column(Numeric(12, 2), nullable=False)
    options_selected = Column(JSONB, nullable=True)
    options_surcharge = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    quantity = Column(Integer, nullable=False, default=1)
    line_total = Column(Numeric(12, 2), nullable=False)
    item_note = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    # Relationships
    order = relationship("Order", back_populates="items")
    food_item = relationship("FoodItem", back_populates="order_items")

    def __repr__(self) -> str:
        return f"<OrderItem id={self.id} order_id={self.order_id} name='{self.item_name_snapshot}' qty={self.quantity}>"


class Delivery(Base):
    """Bảng DELIVERIES: Thông tin phiên điều phối cuốc xe và quá trình giao hàng."""

    __tablename__ = "deliveries"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    order_id = Column(
        BigInteger,
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    driver_id = Column(
        BigInteger,
        ForeignKey("drivers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status = Column(
        Enum(DeliveryStatus, name="delivery_status_enum", native_enum=True),
        nullable=False,
        default=DeliveryStatus.BROADCASTING,
        index=True,
    )
    distance_km = Column(Numeric(6, 2), nullable=False, default=Decimal("1.50"))
    shipping_fee = Column(Numeric(12, 2), nullable=False)
    driver_net_earning = Column(Numeric(12, 2), nullable=False)
    cod_collected_amount = Column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    proof_image_url = Column(String(500), nullable=True)
    assigned_at = Column(DateTime(timezone=True), nullable=True)
    arrived_at_store_at = Column(DateTime(timezone=True), nullable=True)
    settled_at = Column(DateTime(timezone=True), nullable=True)
    cod_reserved_amount = Column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    cod_reserve_released_at = Column(DateTime(timezone=True), nullable=True)
    picked_up_at = Column(DateTime(timezone=True), nullable=True)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # Relationships
    order = relationship("Order", back_populates="delivery")
    driver = relationship("Driver", back_populates="deliveries")

    def __repr__(self) -> str:
        return f"<Delivery id={self.id} order_id={self.order_id} driver_id={self.driver_id} status='{self.status.value}'>"


class Payment(Base):
    """Bảng PAYMENTS: Giao dịch thanh toán điện tử (VNPay, MoMo, Ví) và COD."""

    __tablename__ = "payments"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    order_id = Column(
        BigInteger,
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    payer_id = Column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    transaction_ref = Column(String(80), nullable=False, unique=True)
    method = Column(
        Enum(PaymentMethod, name="payment_method_enum", native_enum=True),
        nullable=False,
    )
    status = Column(
        Enum(PaymentStatus, name="payment_status_enum", native_enum=True),
        nullable=False,
        default=PaymentStatus.UNPAID,
        index=True,
    )
    amount = Column(Numeric(12, 2), nullable=False)
    gateway_response_token = Column(String(255), nullable=True)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    refunded_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # Relationships
    order = relationship("Order", back_populates="payments")
    payer = relationship("User", back_populates="payments")

    def __repr__(self) -> str:
        return f"<Payment id={self.id} order_id={self.order_id} method='{self.method.value}' status='{self.status.value}' amount={self.amount}>"


class Wallet(Base):
    """Bảng WALLETS: Quản lý số dư ví tài xế, nhà hàng và khách hàng."""

    __tablename__ = "wallets"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    owner_type = Column(
        Enum(WalletOwner, name="wallet_owner_enum", native_enum=True),
        nullable=False,
        index=True,
    )
    balance = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    locked_balance = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    min_required_balance = Column(
        Numeric(14, 2), nullable=False, default=Decimal("100000.00")
    )
    is_locked_for_dispatch = Column(Boolean, nullable=False, default=False)
    currency = Column(String(10), nullable=False, default="VND")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # Relationships
    user = relationship("User", back_populates="wallet")
    transactions = relationship(
        "WalletTransaction", back_populates="wallet", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Wallet id={self.id} user_id={self.user_id} owner='{self.owner_type.value}' balance={self.balance}>"


class WalletTransaction(Base):
    """Bảng WALLET_TRANSACTIONS: Lịch sử biến động số dư ví (nạp, rút, thù lao, đối soát COD)."""

    __tablename__ = "wallet_transactions"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    wallet_id = Column(
        BigInteger,
        ForeignKey("wallets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    order_id = Column(
        BigInteger, ForeignKey("orders.id", ondelete="SET NULL"), nullable=True
    )
    tx_type = Column(
        Enum(WalletTxType, name="wallet_tx_type_enum", native_enum=True), nullable=False
    )
    amount = Column(Numeric(14, 2), nullable=False)
    balance_before = Column(Numeric(14, 2), nullable=False)
    balance_after = Column(Numeric(14, 2), nullable=False)
    description = Column(String(300), nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    # Relationships
    wallet = relationship("Wallet", back_populates="transactions")
    order = relationship("Order", back_populates="wallet_transactions")

    def __repr__(self) -> str:
        return f"<WalletTransaction id={self.id} wallet_id={self.wallet_id} type='{self.tx_type.value}' amount={self.amount}>"
