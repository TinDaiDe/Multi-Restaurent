"""Single-use sandbox receipts, bound to customer, amount, method and expiry."""

import hashlib
import os
import secrets
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.model.operations import PaymentIntent
from app.model.entities import utcnow
from app.services.fees import money


class PaymentService:
    @staticmethod
    def sandbox_enabled():
        if os.getenv("APP_ENV", "").strip().lower() == "production":
            return False
        return os.getenv("ENABLE_SANDBOX_PAYMENTS", "false").lower() == "true"

    @classmethod
    def issue(cls, db, user_id, method, amount):
        if not cls.sandbox_enabled():
            raise HTTPException(
                501,
                "Cổng thanh toán chưa được cấu hình. Vui lòng chọn COD hoặc ví nội bộ.",
            )
        if method not in {"VNPAY", "MOMO"}:
            raise HTTPException(422, "Biên nhận chỉ dành cho VNPAY hoặc MOMO.")
        token = secrets.token_urlsafe(48)
        db.add(
            PaymentIntent(
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                user_id=user_id,
                method=method,
                amount=money(amount),
                expires_at=utcnow() + timedelta(minutes=5),
            )
        )
        db.commit()
        return {
            "payment_token": token,
            "payment_method": method,
            "amount": float(amount),
            "expires_in": 300,
            "sandbox": True,
        }

    @classmethod
    def consume(cls, db, user_id, method, amount, token, order_id):
        if not cls.sandbox_enabled():
            raise HTTPException(501, "Chưa tích hợp thanh toán trực tuyến.")
        intent = db.scalar(
            select(PaymentIntent)
            .where(
                PaymentIntent.token_hash
                == hashlib.sha256((token or "").encode()).hexdigest()
            )
            .with_for_update()
        )
        now = utcnow()
        if (
            not intent
            or intent.user_id != user_id
            or intent.method != method
            or intent.amount != money(amount)
        ):
            raise HTTPException(
                422,
                "Biên nhận thanh toán không khớp khách hàng, phương thức hoặc tổng tiền.",
            )
        expiry = intent.expires_at
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=now.tzinfo)
        if intent.used_order_id is not None or expiry <= now:
            raise HTTPException(409, "Biên nhận đã sử dụng hoặc đã hết hạn.")
        intent.used_order_id = order_id
