"""Pydantic schemas for Merchant APIs (STT 22–32)."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
    field_validator,
)

from app.schemas.customer import Latitude, Longitude, Name, Payload

ALLOWED_MEDIA_PREFIXES = ("http://", "https://", "/static/", "/api/v1/common/uploads/")


def _validate_media_url(value: str | None) -> str | None:
    if value is None or value == "":
        return value
    if not value.startswith(ALLOWED_MEDIA_PREFIXES):
        raise ValueError(
            "URL ảnh phải bắt đầu bằng http://, https://, /static/ hoặc /api/v1/common/uploads/."
        )
    return value


def _validate_hhmm(value: str | None) -> str | None:
    if value is None:
        return value
    parts = value.split(":")
    try:
        h, m = int(parts[0]), int(parts[1])
        s = int(parts[2]) if len(parts) > 2 else 0
    except (ValueError, IndexError) as exc:
        raise ValueError("Giờ không hợp lệ (định dạng HH:MM).") from exc
    if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= s <= 59):
        raise ValueError("Giờ phải nằm trong khoảng 00:00 đến 23:59.")
    return value


class ToppingItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
        ]
        | None
    ) = None
    title: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
        ]
        | None
    ) = None
    price: Decimal = Field(
        default=Decimal("0"), ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )

    @model_validator(mode="after")
    def ensure_label(self):
        label = self.name or self.title
        if not label:
            raise ValueError("Topping cần có name hoặc title.")
        self.name = label
        self.title = label
        return self


class MerchantOrderStatusPayload(Payload):
    status: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)
    ]
    reason: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
        ]
        | None
    ) = None


class MerchantCategoryPayload(Payload):
    name: Name
    slug: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
        ]
        | None
    ) = None
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None
    display_order: int = Field(default=0, ge=0, le=1000)


class DishOption(Payload):
    title: Name
    price: Decimal = Field(
        default=Decimal("0"), ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )


class DishOptionGroup(Payload):
    name: Name
    required: bool = False
    min_select: int | None = Field(default=None, ge=0, le=50)
    max_select: int | None = Field(default=None, ge=1, le=50)
    options: list[DishOption] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def bounds(self):
        self.min_select = (
            self.min_select
            if self.min_select is not None
            else (1 if self.required else 0)
        )
        self.max_select = (
            self.max_select
            if self.max_select is not None
            else (1 if self.required else len(self.options))
        )
        if self.required and self.min_select == 0:
            raise ValueError("Nhóm bắt buộc phải có ít nhất một lựa chọn.")
        if not self.min_select <= self.max_select <= len(self.options):
            raise ValueError("Giới hạn lựa chọn không phù hợp với số tùy chọn.")
        if len({o.title for o in self.options}) != len(self.options):
            raise ValueError("Tên tùy chọn bị trùng.")
        return self


class DishOptions(Payload):
    groups: list[DishOptionGroup] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def unique_names(self):
        if len({g.name for g in self.groups}) != len(self.groups):
            raise ValueError("Tên nhóm tùy chọn bị trùng.")
        return self


class OptionsSchemaPayload(Payload):
    options_schema: dict | None = None

    @field_validator("options_schema")
    @classmethod
    def valid_options(cls, value):
        if value is None:
            return value
        data = DishOptions.model_validate(value).model_dump(mode="json")
        for group in data["groups"]:
            for option in group["options"]:
                option["price"] = float(option["price"])
        return data


class MerchantDishPayload(OptionsSchemaPayload):
    name: Name
    category: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
    ] = "Cơm & Món Mặn"
    menu_id: int | None = Field(default=None, gt=0)
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None
    ) = None
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    discount_price: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )
    image_url: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None
    toppings: list[ToppingItem] = Field(default_factory=list, max_length=50)
    options_schema: dict | None = None
    prep_time_minutes: int = Field(default=15, ge=1, le=240)
    is_available: bool = True

    @field_validator("image_url")
    @classmethod
    def check_image_url(cls, value):
        return _validate_media_url(value)

    @model_validator(mode="after")
    def check_discount_price(self):
        if self.discount_price is not None and self.discount_price > self.price:
            raise ValueError("Giá khuyến mãi phải nhỏ hơn hoặc bằng giá gốc.")
        return self


class MerchantDishUpdatePayload(OptionsSchemaPayload):
    name: Name | None = None
    category: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
        ]
        | None
    ) = None
    menu_id: int | None = Field(default=None, gt=0)
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None
    ) = None
    price: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )
    discount_price: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )
    image_url: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None
    toppings: list[ToppingItem] | None = Field(default=None, max_length=50)
    options_schema: dict | None = None
    prep_time_minutes: int | None = Field(default=None, ge=1, le=240)
    is_available: bool | None = None

    @field_validator("image_url")
    @classmethod
    def check_image_url(cls, value):
        return _validate_media_url(value)

    @model_validator(mode="after")
    def check_discount_price(self):
        if (
            self.price is not None
            and self.discount_price is not None
            and self.discount_price > self.price
        ):
            raise ValueError("Giá khuyến mãi phải nhỏ hơn hoặc bằng giá gốc.")
        return self


class DishAvailabilityPayload(Payload):
    is_available: bool = Field(strict=True)


class MerchantProfileUpdatePayload(Payload):
    name: Name | None = None
    phone: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=6, max_length=20)
        ]
        | None
    ) = None
    address: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)
        ]
        | None
    ) = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    open_time: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, pattern=r"^\d{2}:\d{2}(:\d{2})?$"),
        ]
        | None
    ) = None
    close_time: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, pattern=r"^\d{2}:\d{2}(:\d{2})?$"),
        ]
        | None
    ) = None
    opening_time: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, pattern=r"^\d{2}:\d{2}(:\d{2})?$"),
        ]
        | None
    ) = None
    closing_time: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, pattern=r"^\d{2}:\d{2}(:\d{2})?$"),
        ]
        | None
    ) = None
    is_accepting_orders: bool | None = None
    is_open: bool | None = None
    prep_time_minutes: int | None = Field(default=None, ge=1, le=240)
    max_delivery_radius_km: float | None = Field(default=None, gt=0, le=50)
    avatar_url: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None
    banner_url: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None

    @field_validator("open_time", "close_time", "opening_time", "closing_time")
    @classmethod
    def check_time_range(cls, value):
        return _validate_hhmm(value)

    @field_validator("avatar_url", "banner_url")
    @classmethod
    def check_media_urls(cls, value):
        return _validate_media_url(value)
