"""Pydantic schemas for Authentication, OTP, Partner Onboarding & Common Upload APIs."""

from datetime import time as dt_time
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StringConstraints, model_validator

from app.schemas.customer import Latitude, Longitude, Name, Payload
from app.services.phone import is_phone_like, normalize_phone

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
PhoneStr = Annotated[
    str,
    BeforeValidator(normalize_phone),
    StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{9,15}$"),
]
PasswordStr = Annotated[str, StringConstraints(min_length=8, max_length=128)]
OtpStr = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{6}$")]


class RegisterPayload(Payload):
    username: Name | None = None
    full_name: Name | None = None
    email: EmailStr | None = None
    password: PasswordStr
    phone: PhoneStr
    role: Literal[
        "customer",
        "merchant",
        "restaurant",
        "driver",
        "CUSTOMER",
        "RESTAURANT_MANAGER",
        "RESTAURANT",
        "MERCHANT",
        "DRIVER",
    ] = "customer"
    restaurant_name: Name | None = None
    restaurant_address: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)]
        | None
    ) = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    license_plate: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=20)]
        | None
    ) = None
    vehicle_type: Literal["MOTORBIKE", "ELECTRIC_SCOOTER", "BICYCLE", "CAR"] = (
        "MOTORBIKE"
    )

    @model_validator(mode="after")
    def resolve_display_name(self):
        resolved = self.full_name or self.username
        if not resolved:
            raise ValueError("Cần cung cấp họ tên hoặc username.")
        self.full_name = resolved
        self.username = self.username or resolved
        return self


class CustomerRegisterPayload(Payload):
    full_name: Name
    phone_number: PhoneStr
    password: PasswordStr
    confirm_password: PasswordStr
    email: EmailStr | None = None

    @model_validator(mode="after")
    def check_passwords(self):
        if self.password != self.confirm_password:
            raise ValueError("Mật khẩu xác nhận không khớp.")
        return self


class DriverRegisterPayload(Payload):
    full_name: Name
    phone_number: PhoneStr
    password: PasswordStr
    confirm_password: PasswordStr
    email: EmailStr | None = None
    vehicle_type: Literal["MOTORBIKE", "ELECTRIC_SCOOTER", "BICYCLE", "CAR"] = (
        "MOTORBIKE"
    )
    license_plate: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=4, max_length=20)
    ]

    @model_validator(mode="after")
    def check_passwords(self):
        if self.password != self.confirm_password:
            raise ValueError("Mật khẩu xác nhận không khớp.")
        return self


class RestaurantRegisterPayload(Payload):
    full_name: Name
    phone_number: PhoneStr
    password: PasswordStr
    confirm_password: PasswordStr
    email: EmailStr | None = None
    restaurant_name: Name
    restaurant_address: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)
    ]
    opening_time: dt_time = dt_time(7, 0)
    closing_time: dt_time = dt_time(21, 30)
    latitude: Latitude | None = None
    longitude: Longitude | None = None

    @model_validator(mode="after")
    def check_passwords(self):
        if self.password != self.confirm_password:
            raise ValueError("Mật khẩu xác nhận không khớp.")
        return self


class SendOtpPayload(Payload):
    phone_number: PhoneStr
    purpose: Literal["REGISTER", "RESET_PASSWORD", "CHANGE_PHONE"] = "REGISTER"


class VerifyOtpPayload(Payload):
    phone_number: PhoneStr
    otp_code: OtpStr
    purpose: Literal["REGISTER", "RESET_PASSWORD", "CHANGE_PHONE"] = "REGISTER"


class ChangePhonePayload(Payload):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_phone_number: PhoneStr
    otp_code: OtpStr


class ForgotPasswordResetPayload(Payload):
    reset_token: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=16, max_length=2048)
    ]
    new_password: PasswordStr
    confirm_password: PasswordStr

    @model_validator(mode="after")
    def check_passwords(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Mật khẩu xác nhận không khớp.")
        return self


class KycRejectPayload(Payload):
    reject_reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)
    ]


class KycApprovePayload(Payload):
    note: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None
    ) = None


class LoginPayload(Payload):
    username: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
        | None
    ) = None
    phone_number: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
        | None
    ) = None
    phone: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
        | None
    ) = None
    email: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
        | None
    ) = None
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]

    @model_validator(mode="after")
    def resolve_identifier(self):
        resolved = self.phone_number or self.phone or self.username or self.email
        if not resolved:
            raise ValueError("Vui lòng nhập số điện thoại hoặc email.")
        self.username = (
            normalize_phone(resolved) if is_phone_like(resolved) else resolved.strip()
        )
        return self


class RefreshTokenPayload(Payload):
    refresh_token: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=16, max_length=2048)
    ]


class LogoutPayload(Payload):
    refresh_token: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=16, max_length=2048)]
        | None
    ) = None
