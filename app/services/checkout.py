"""Read-only checkout preview; final checkout always validates and calculates again."""

from decimal import Decimal
from app.services import customer


class CheckoutService:
    @staticmethod
    def quote(db, user, payload):
        address = customer.resolve_address(user, payload)
        quote = customer.quote_cart(db, user.id, address.latitude, address.longitude)
        discount, _ = customer.voucher_discount(
            db, payload.voucher_code, Decimal(str(quote["subtotal"] or 0))
        )
        quote["discount_amount"] = float(discount)
        quote["total_amount"] = round(
            float(quote["estimated_total"] or 0) - float(discount), 2
        )
        quote["delivery_address"] = address.model_dump()
        return quote
