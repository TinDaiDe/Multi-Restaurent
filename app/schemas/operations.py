from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.schemas.customer import Payload, Latitude, Longitude

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=255)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False)]
Rate = Annotated[Decimal, Field(ge=0, le=1, max_digits=5, decimal_places=4, allow_inf_nan=False)]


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


class UserStatusPayload(Payload):
    status: Literal["ACTIVE", "SUSPENDED", "PENDING_APPROVAL"]
    reason: Reason


class CancelOrderPayload(Payload):
    reason: Reason


class FeeSettingsPayload(Payload):
    version: int = Field(ge=1, strict=True)
    base_fee: Money
    base_distance_km: Decimal = Field(gt=0, le=100, decimal_places=2, allow_inf_nan=False)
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
