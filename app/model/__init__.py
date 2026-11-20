"""Package app.model: Cung cấp kết nối CSDL và toàn bộ 11 ORM Entities lõi & giao dịch."""
from app.model.database import Base, SessionLocal, engine, get_db, get_engine
from app.model.customer import CartItem, Voucher
from app.model.operations import AuditLog, DriverLocationLog, DriverOffer, FeeSettings, LoginAttempt, OrderReview, SystemConfig
from app.model.entities import (
    Delivery,
    DeliveryStatus,
    Driver,
    FoodItem,
    Menu,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Restaurant,
    User,
    UserRole,
    UserStatus,
    VehicleType,
    Wallet,
    WalletOwner,
    WalletTransaction,
    WalletTxType,
)

__all__ = [
    # Core database
    "Base",
    "engine",
    "SessionLocal",
    "get_db",
    "get_engine",
    # Enums
    "UserRole",
    "UserStatus",
    "VehicleType",
    "OrderStatus",
    "PaymentMethod",
    "PaymentStatus",
    "DeliveryStatus",
    "WalletOwner",
    "WalletTxType",
    # Core Models
    "User",
    "Restaurant",
    "Driver",
    "Menu",
    "FoodItem",
    # Transaction & Operations Models
    "Order",
    "OrderItem",
    "Delivery",
    "Payment",
    "Wallet",
    "WalletTransaction",
]
