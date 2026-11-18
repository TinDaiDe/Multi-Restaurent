"""Pydantic schemas for Authentication & Common Upload APIs (STT 17–21)."""
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.schemas.customer import Latitude, Longitude, Name, Payload

EmailStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        min_length=5,
        max_length=255,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]
PhoneStr = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{9,15}$")]
PasswordStr = Annotated[str, StringConstraints(min_length=8, max_length=128)]


class RegisterPayload(Payload):
    username: Name | None = None
    full_name: Name | None = None
    email: EmailStr
    password: PasswordStr
    phone: PhoneStr
    role: Literal[
        "customer",
        "merchant",
        "driver",
        "CUSTOMER",
        "RESTAURANT_MANAGER",
        "MERCHANT",
        "DRIVER",
    ] = "customer"
    restaurant_name: Name | None = None
    restaurant_address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)] | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    license_plate: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=20)] | None = None
    vehicle_type: Literal["MOTORBIKE", "ELECTRIC_SCOOTER", "BICYCLE", "CAR"] = "MOTORBIKE"

    @model_validator(mode="after")
    def resolve_display_name(self):
        resolved = self.full_name or self.username
        if not resolved:
            raise ValueError("Cần cung cấp username hoặc full_name.")
        self.full_name = resolved
        self.username = self.username or resolved
        return self


class LoginPayload(Payload):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class RefreshTokenPayload(Payload):
    refresh_token: Annotated[str, StringConstraints(strip_whitespace=True, min_length=16, max_length=2048)]


class LogoutPayload(Payload):
    refresh_token: Annotated[str, StringConstraints(strip_whitespace=True, min_length=16, max_length=2048)] | None = None
