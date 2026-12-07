from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.schemas.customer import Payload, Latitude, Longitude

Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=255)
]
Money = Annotated[
    Decimal, Field(ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
]
PositiveMoney = Annotated[
    Decimal,
    Field(
        gt=0,
        le=Decimal("50000000"),
        max_digits=12,
        decimal_places=2,
        allow_inf_nan=False,
    ),
]
Rate = Annotated[
    Decimal, Field(ge=0, le=1, max_digits=5, decimal_places=4, allow_inf_nan=False)
]


class DriverStatusPayload(Payload):
    is_online: bool = Field(strict=True)


class DriverLocationPayload(Payload):
    latitude: Latitude
    longitude: Longitude
    heading: float | None = Field(default=None, ge=0, le=360, allow_inf_nan=False)
    speed_kmh: float | None = Field(default=None, ge=0, le=300, allow_inf_nan=False)
    accuracy_m: float | None = Field(default=None, ge=0, le=5000, allow_inf_nan=False)


class DriverResponsePayload(Payload):
    action: Literal["ACCEPT", "DECLINE"]


class CompleteDeliveryPayload(Payload):
    cod_collected: bool = Field(default=False, strict=True)


class DriverStepPayload(CompleteDeliveryPayload):
    step: Literal["ARRIVED_AT_STORE", "PICKED_UP", "DELIVERED"]


class DriverReleasePayload(Payload):
    reason: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None
    ) = None


class UserStatusPayload(Payload):
    status: Literal["ACTIVE", "SUSPENDED", "PENDING_APPROVAL"]
    reason: Reason


class CancelOrderPayload(Payload):
    reason: Reason


class UserRolePayload(Payload):
    role: Literal["CUSTOMER", "RESTAURANT_MANAGER", "DRIVER"]
    reason: Reason


class AssignDriverPayload(Payload):
    driver_id: int = Field(gt=0)
    reason: Reason


class RedispatchPayload(Payload):
    radius_km: Decimal = Field(gt=0, le=20, decimal_places=2, allow_inf_nan=False)
    bonus: Decimal = Field(
        default=Decimal("0"), ge=0, le=5000000, decimal_places=2, allow_inf_nan=False
    )
    reason: Reason


class FeeSettingsPayload(Payload):
    version: int = Field(ge=1, strict=True)
    base_fee: Money
    base_distance_km: Decimal = Field(
        gt=0, le=100, decimal_places=2, allow_inf_nan=False
    )
    per_km_fee: Money
    night_surcharge: Money
    night_start_hour: int = Field(ge=0, le=23, strict=True)
    night_end_hour: int = Field(ge=0, le=23, strict=True)
    restaurant_commission_rate: Rate
    driver_commission_rate: Rate

    @model_validator(mode="after")
    def different_hours(self):
        if self.night_start_hour == self.night_end_hour:
            raise ValueError("Giờ bắt đầu và kết thúc phụ phí phải khác nhau.")
        return self


class CreateOrderReviewPayload(Payload):
    restaurant_rating: int = Field(ge=1, le=5)
    driver_rating: int | None = Field(default=None, ge=1, le=5)
    comment: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None


class VoucherCreatePayload(Payload):
    code: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=50)
    ]
    discount_type: Literal["FIXED", "PERCENT"]
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    min_subtotal: Money = Decimal("0.00")
    max_discount: Money | None = None
    usage_limit: int | None = Field(default=None, ge=1)
    is_active: bool = True
    starts_at: datetime | None = None
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def validate_percent(self):
        if self.discount_type == "PERCENT" and self.amount > Decimal("100"):
            raise ValueError("Voucher phần trăm không được vượt quá 100%.")
        if self.starts_at and self.expires_at and self.expires_at <= self.starts_at:
            raise ValueError("expires_at phải sau starts_at.")
        return self


class VoucherUpdatePayload(Payload):
    is_active: bool | None = None
    amount: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )
    min_subtotal: Money | None = None
    max_discount: Money | None = None
    usage_limit: int | None = Field(default=None, ge=1)
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def non_empty(self):
        if not self.model_fields_set:
            raise ValueError("Cần ít nhất một trường cập nhật.")
        return self
