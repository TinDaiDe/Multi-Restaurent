"""Customer API request contracts. Prices always come from the database."""

from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Selection(Payload):
    group: Name
    option: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]


class AddCartItem(Payload):
    dish_id: int = Field(gt=0)
    quantity: int = Field(default=1, ge=1, le=99, strict=True)
    selected_toppings: list[Selection] = Field(default_factory=list, max_length=100)
    note: str = Field(default="", max_length=255)


class UpdateCartItem(Payload):
    quantity: int | None = Field(default=None, ge=1, le=99, strict=True)
    selected_toppings: list[Selection] | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_patch(self):
        if not self.model_fields_set or any(
            getattr(self, key) is None for key in self.model_fields_set
        ):
            raise ValueError("Cần ít nhất một trường cập nhật, không nhận null.")
        return self


class DeliveryAddress(Payload):
    address: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=5, max_length=350)
    ]
    latitude: Latitude
    longitude: Longitude


class SavedAddress(DeliveryAddress):
    id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=64)
    label: str = Field(default="Nhà", max_length=50)
    is_default: bool = False


class CancelOrderPayload(Payload):
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ] = "Khách hàng yêu cầu hủy đơn."


class CreateOrder(Payload):
    recipient_name: Name | None = None
    recipient_phone: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{9,15}$")
        ]
        | None
    ) = None
    delivery_address: (
        DeliveryAddress
        | Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=5, max_length=350)
        ]
    )
    delivery_latitude: Latitude | None = None
    delivery_longitude: Longitude | None = None
    payment_method: Literal["COD", "VNPAY", "MOMO", "WALLET"] = "COD"
    payment_token: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=3, max_length=255)
        ]
        | None
    ) = None
    voucher_code: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
        ]
        | None
    ) = None
    note: str | None = Field(default=None, max_length=1000)


class UpdateProfile(Payload):
    full_name: Name | None = None
    phone: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9]{9,15}$")
        ]
        | None
    ) = None
    avatar_url: (
        Annotated[
            str,
            StringConstraints(
                max_length=500, pattern=r"^(https?://|/static/|/api/v1/common/uploads/)"
            ),
        ]
        | None
    ) = None
    addresses: list[SavedAddress] | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def validate_patch(self):
        if not self.model_fields_set:
            raise ValueError("Cần ít nhất một trường cập nhật.")
        for key in self.model_fields_set - {"avatar_url"}:
            if getattr(self, key) is None:
                raise ValueError(f"{key} không được null.")
        if self.addresses:
            if len({a.id for a in self.addresses}) != len(self.addresses):
                raise ValueError("ID địa chỉ bị trùng.")
            if sum(a.is_default for a in self.addresses) > 1:
                raise ValueError("Chỉ có một địa chỉ mặc định.")
        return self
