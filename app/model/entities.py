"""Khai báo các ORM Models (SQLAlchemy) tương ứng với Database Schema.

Định nghĩa các Class thực thể (User, Restaurant, Driver, Menu, FoodItem)
đóng vai trò 'Kẻ thông ngôn kho dữ liệu' theo chuẩn nghiệp vụ của dự án.
"""
from datetime import datetime, time
from enum import Enum as PyEnum
from typing import List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Time,
    Enum,
    text,
)
from sqlalchemy.orm import relationship
from geoalchemy2 import Geometry

from app.model.database import Base


# =============================================================================
# ENUMS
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


class VehicleType(str, PyEnum):
    MOTORBIKE = "MOTORBIKE"
    ELECTRIC_SCOOTER = "ELECTRIC_SCOOTER"
    BICYCLE = "BICYCLE"
    CAR = "CAR"


# =============================================================================
# MODELS
# =============================================================================
class User(Base):
    """Bảng USERS: Quản lý tài khoản toàn hệ thống và phân quyền RBAC."""
    __tablename__ = "users"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    full_name = Column(String(150), nullable=False)
    email = Column(String(255), nullable=False, unique=True, index=True)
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
    is_verified = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    restaurant = relationship("Restaurant", back_populates="owner", uselist=False, cascade="all, delete-orphan")
    driver_profile = relationship("Driver", back_populates="user", uselist=False, cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<User id={self.id} email='{self.email}' role='{self.role.value}'>"


class Restaurant(Base):
    """Bảng RESTAURANTS: Thông tin nhà hàng, giờ mở cửa & tọa độ địa lý PostGIS."""
    __tablename__ = "restaurants"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    owner_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    name = Column(String(200), nullable=False)
    slug = Column(String(250), nullable=False, unique=True, index=True)
    phone = Column(String(20), nullable=False)
    address = Column(String(300), nullable=False)
    latitude = Column(Numeric(10, 7), nullable=False)
    longitude = Column(Numeric(10, 7), nullable=False)
    max_delivery_radius_km = Column(Float, nullable=False, default=7.0)
    opening_time = Column(Time, nullable=False, default=time(7, 0))
    closing_time = Column(Time, nullable=False, default=time(21, 30))
    is_active = Column(Boolean, nullable=False, default=True)
    is_open = Column(Boolean, nullable=False, default=True)
    prep_time_minutes = Column(Integer, nullable=False, default=15)
    rating_avg = Column(Numeric(3, 2), nullable=False, default=5.00)
    rating_count = Column(Integer, nullable=False, default=0)
    avatar_url = Column(String(500), nullable=True)
    banner_url = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # PostGIS Point (SRID 4326)
    geom = Column(Geometry(geometry_type="POINT", srid=4326), nullable=True)

    # Relationships
    owner = relationship("User", back_populates="restaurant")
    menus = relationship("Menu", back_populates="restaurant", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Restaurant id={self.id} name='{self.name}' is_open={self.is_open}>"


class Driver(Base):
    """Bảng DRIVERS: Thông tin tài xế, phương tiện, tọa độ trực tiếp và trạng thái."""
    __tablename__ = "drivers"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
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
    rating_avg = Column(Numeric(3, 2), nullable=False, default=5.00)
    rating_count = Column(Integer, nullable=False, default=0)
    wallet_balance = Column(Numeric(12, 2), nullable=False, default=0.00)
    last_active_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # PostGIS Point (SRID 4326)
    geom = Column(Geometry(geometry_type="POINT", srid=4326), nullable=True)

    # Relationships
    user = relationship("User", back_populates="driver_profile")

    def __repr__(self) -> str:
        return f"<Driver id={self.id} plate='{self.license_plate}' online={self.is_online}>"


class Menu(Base):
    """Bảng MENUS: Danh mục thực đơn của từng nhà hàng."""
    __tablename__ = "menus"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    restaurant_id = Column(BigInteger, ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(150), nullable=False)
    description = Column(String(500), nullable=True)
    display_order = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    restaurant = relationship("Restaurant", back_populates="menus")
    food_items = relationship("FoodItem", back_populates="menu", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Menu id={self.id} name='{self.name}' restaurant_id={self.restaurant_id}>"


class FoodItem(Base):
    """Bảng FOOD_ITEMS: Từng món ăn chi tiết, giá tiền, trạng thái còn/hết hàng."""
    __tablename__ = "food_items"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    restaurant_id = Column(BigInteger, ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    menu_id = Column(BigInteger, ForeignKey("menus.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    description = Column(String(1000), nullable=True)
    base_price = Column(Numeric(12, 2), nullable=False)
    discount_price = Column(Numeric(12, 2), nullable=True)
    image_url = Column(String(500), nullable=True)
    is_available = Column(Boolean, nullable=False, default=True, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    prep_time_minutes = Column(Integer, nullable=False, default=15)
    created_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    menu = relationship("Menu", back_populates="food_items")

    def __repr__(self) -> str:
        return f"<FoodItem id={self.id} name='{self.name}' price={self.base_price} is_available={self.is_available}>"
