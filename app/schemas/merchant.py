"""Pydantic schemas for Merchant APIs (STT 22–32)."""
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.customer import Latitude, Longitude, Name, Payload


class ToppingItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    price: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False)

    @model_validator(mode="after")
    def ensure_label(self):
        label = self.name or self.title
        if not label:
            raise ValueError("Topping cần có name hoặc title.")
        self.name = label
        self.title = label
        return self


class MerchantOrderStatusPayload(Payload):
    status: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)] | None = None


class MerchantCategoryPayload(Payload):
    name: Name
    slug: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)] | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    display_order: int = Field(default=0, ge=0, le=1000)


class MerchantDishPayload(Payload):
    name: Name
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)] = "Cơm & Món Mặn"
    menu_id: int | None = Field(default=None, gt=0)
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    discount_price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    image_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    toppings: list[ToppingItem] = Field(default_factory=list, max_length=50)
    options_schema: dict | None = None
    prep_time_minutes: int = Field(default=15, ge=1, le=240)
    is_available: bool = True


class MerchantDishUpdatePayload(Payload):
    name: Name | None = None
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)] | None = None
    menu_id: int | None = Field(default=None, gt=0)
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    discount_price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    image_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    toppings: list[ToppingItem] | None = Field(default=None, max_length=50)
    options_schema: dict | None = None
    prep_time_minutes: int | None = Field(default=None, ge=1, le=240)
    is_available: bool | None = None


class DishAvailabilityPayload(Payload):
    is_available: bool = Field(strict=True)


class MerchantProfileUpdatePayload(Payload):
    name: Name | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=20)] | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)] | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    open_time: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{2}:\d{2}(:\d{2})?$")] | None = None
    close_time: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{2}:\d{2}(:\d{2})?$")] | None = None
    opening_time: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{2}:\d{2}(:\d{2})?$")] | None = None
    closing_time: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{2}:\d{2}(:\d{2})?$")] | None = None
    is_accepting_orders: bool | None = None
    is_open: bool | None = None
    prep_time_minutes: int | None = Field(default=None, ge=1, le=240)
    max_delivery_radius_km: float | None = Field(default=None, gt=0, le=50)
    avatar_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    banner_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
