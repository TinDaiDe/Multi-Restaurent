"""Phone OTP generation, OOP provider abstraction, multi-layer throttling, and verification lifecycle."""

from abc import ABC, abstractmethod
import base64
from datetime import timedelta, timezone
import hashlib
import hmac
import json
import os
import re
import secrets
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.model.entities import utcnow
from app.model.operations import OtpVerification
from app.services.phone import e164, normalize_phone

OTP_EXPIRY_MINUTES = 5
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 30
OTP_MAX_PHONE_PER_HOUR = 5
OTP_MAX_IP_PER_HOUR = 30
OTP_SANDBOX_FALLBACK = "123456"
VALID_OTP_PURPOSES = {"REGISTER", "RESET_PASSWORD", "CHANGE_PHONE"}


def is_sandbox_mode() -> bool:
    if os.getenv("APP_ENV", "").strip().lower() == "production":
        return False
    raw = os.getenv("OTP_SANDBOX_MODE")
    if raw is not None:
        return raw.strip().lower() == "true"
    return bool(os.getenv("TEST_DATABASE_URL"))


class OtpProvider(ABC):
    """Abstract SMS/OTP delivery provider."""

    @abstractmethod
    def start(self, phone: str, code: str) -> str | None:
        pass

    @abstractmethod
    def check(self, record: OtpVerification, code: str) -> bool:
        pass


class SandboxOtpProvider(OtpProvider):
    """Local development sandbox provider logging codes and accepting demo fallback."""

    def start(self, phone: str, code: str) -> str | None:
        print(
            f"[OTP SANDBOX] phone={phone} code={code} fallback={OTP_SANDBOX_FALLBACK}"
        )
        return None

    def check(self, record: OtpVerification, code: str) -> bool:
        return hmac.compare_digest(record.otp_code, code) or hmac.compare_digest(
            code, OTP_SANDBOX_FALLBACK
        )


class TwilioVerifyProvider(OtpProvider):
    """Production SMS provider adapter backed by Twilio Verify API."""

    def _request(self, path: str, data: dict) -> dict:
        sid = os.getenv("TWILIO_ACCOUNT_SID", "")
        key = os.getenv("TWILIO_AUTH_TOKEN", "")
        service = os.getenv("TWILIO_VERIFY_SERVICE_SID", "")
        if (
            not re.fullmatch(r"AC[a-fA-F0-9]{32}", sid)
            or not key
            or not re.fullmatch(r"VA[a-fA-F0-9]{32}", service)
        ):
            raise HTTPException(503, "Chưa cấu hình đầy đủ dịch vụ SMS Twilio.")
        token = base64.b64encode((sid + ":" + key).encode()).decode()
        req = Request(
            f"https://verify.twilio.com/v2/Services/{service}/{path}",
            data=urlencode(data).encode(),
            headers={
                "Authorization": "Basic " + token,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        try:
            with urlopen(req, timeout=8) as resp:
                return json.loads(resp.read(65536))
        except Exception as exc:
            raise HTTPException(
                503, "Dịch vụ SMS đang bận; vui lòng thử lại sau."
            ) from exc

    def start(self, phone: str, code: str) -> str | None:
        res = self._request("Verifications", {"To": e164(phone), "Channel": "sms"})
        return res.get("sid")

    def check(self, record: OtpVerification, code: str) -> bool:
        res = self._request(
            "VerificationCheck",
            {"To": e164(record.phone_number), "Code": code},
        )
        return res.get("status") == "approved"


def resolve_otp_provider() -> tuple[str, OtpProvider]:
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    provider_name = os.getenv("OTP_PROVIDER", "").strip().lower()
    if provider_name == "twilio":
        return "twilio", TwilioVerifyProvider()
    if app_env == "production":
        raise HTTPException(
            503,
            "Chế độ OTP sandbox bị tắt ở môi trường production. Vui lòng cấu hình OTP_PROVIDER=twilio.",
        )
    if is_sandbox_mode() or provider_name in ("demo", "sandbox"):
        return "sandbox", SandboxOtpProvider()
    raise HTTPException(503, "Chưa cấu hình nhà cung cấp gửi mã OTP.")


def _hash_ip(client_ip: str | None) -> str:
    raw = (client_ip or "unknown").strip() or "unknown"
    return hashlib.sha256(f"otp-ip:{raw}".encode("utf-8")).hexdigest()


def send_otp(
    db: Session,
    phone_number: str,
    purpose: str,
    *,
    client_ip: str | None = None,
    skip_cooldown: bool = False,
) -> dict:
    try:
        clean_phone = normalize_phone(phone_number)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    clean_purpose = purpose.strip().upper()
    if clean_purpose not in VALID_OTP_PURPOSES:
        raise HTTPException(
            422, "Mục đích OTP phải là REGISTER, RESET_PASSWORD hoặc CHANGE_PHONE."
        )

    provider_name, provider = resolve_otp_provider()
    now = utcnow()
    ip_digest = _hash_ip(client_ip)

    if not skip_cooldown:
        recent = db.scalar(
            select(OtpVerification)
            .where(
                OtpVerification.phone_number == clean_phone,
                OtpVerification.purpose == clean_purpose,
                OtpVerification.is_used.is_(False),
            )
            .order_by(OtpVerification.otp_id.desc())
        )
        if recent is not None:
            created = recent.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            elapsed = (now - created).total_seconds()
            if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
                wait_sec = max(1, int(OTP_RESEND_COOLDOWN_SECONDS - elapsed))
                raise HTTPException(
                    429,
                    f"Vui lòng đợi {wait_sec} giây trước khi yêu cầu gửi lại mã OTP.",
                    headers={"Retry-After": str(wait_sec)},
                )

        one_hour_ago = now - timedelta(hours=1)
        phone_hourly_count = (
            db.scalar(
                select(func.count())
                .select_from(OtpVerification)
                .where(
                    OtpVerification.phone_number == clean_phone,
                    OtpVerification.created_at > one_hour_ago,
                )
            )
            or 0
        )
        if phone_hourly_count >= OTP_MAX_PHONE_PER_HOUR:
            raise HTTPException(
                429, "Số điện thoại đã vượt quá giới hạn 5 mã OTP/giờ. Vui lòng thử lại sau."
            )

        ip_hourly_count = (
            db.scalar(
                select(func.count())
                .select_from(OtpVerification)
                .where(
                    OtpVerification.ip_digest == ip_digest,
                    OtpVerification.created_at > one_hour_ago,
                )
            )
            or 0
        )
        if ip_hourly_count >= OTP_MAX_IP_PER_HOUR:
            raise HTTPException(
                429, "Thiết bị đã gửi quá nhiều yêu cầu OTP. Vui lòng thử lại sau."
            )

    # Invalidate previous unused OTPs for the same phone and purpose
    db.execute(
        update(OtpVerification)
        .where(
            OtpVerification.phone_number == clean_phone,
            OtpVerification.purpose == clean_purpose,
            OtpVerification.is_used.is_(False),
        )
        .values(is_used=True)
    )

    code = f"{secrets.randbelow(1_000_000):06d}"
    provider.start(clean_phone, code)

    record = OtpVerification(
        phone_number=clean_phone,
        otp_code=code,
        purpose=clean_purpose,
        ip_digest=ip_digest,
        expires_at=now + timedelta(minutes=OTP_EXPIRY_MINUTES),
        is_used=False,
        attempt_count=0,
    )
    db.add(record)
    db.commit()

    sandbox = provider_name == "sandbox"
    return {
        "sent": True,
        "phone_number": clean_phone,
        "purpose": clean_purpose,
        "expires_in_seconds": OTP_EXPIRY_MINUTES * 60,
        "sandbox_mode": sandbox,
        "sandbox_otp": code if sandbox else None,
        "message": (
            f"Đã gửi mã OTP (Sandbox: {code} hoặc dùng {OTP_SANDBOX_FALLBACK})."
            if sandbox
            else "Mã OTP đã được gửi đến số điện thoại của bạn."
        ),
    }


def verify_otp(
    db: Session,
    phone_number: str,
    otp_code: str,
    purpose: str,
) -> OtpVerification:
    try:
        clean_phone = normalize_phone(phone_number)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    clean_code = otp_code.strip()
    clean_purpose = purpose.strip().upper()
    if clean_purpose not in VALID_OTP_PURPOSES:
        raise HTTPException(
            422, "Mục đích OTP phải là REGISTER, RESET_PASSWORD hoặc CHANGE_PHONE."
        )

    _, provider = resolve_otp_provider()

    record = db.scalar(
        select(OtpVerification)
        .where(
            OtpVerification.phone_number == clean_phone,
            OtpVerification.purpose == clean_purpose,
            OtpVerification.is_used.is_(False),
        )
        .order_by(OtpVerification.otp_id.desc())
        .with_for_update()
    )
    if record is None:
        raise HTTPException(
            400, "Chưa có mã OTP hợp lệ hoặc mã đã được sử dụng. Vui lòng gửi lại mã."
        )

    if record.attempt_count >= OTP_MAX_ATTEMPTS:
        record.is_used = True
        db.commit()
        raise HTTPException(
            429, "Bạn đã nhập sai OTP quá 5 lần. Vui lòng yêu cầu gửi lại mã mới."
        )

    now = utcnow()
    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        record.is_used = True
        db.commit()
        raise HTTPException(400, "Mã OTP đã hết hạn (quá 5 phút). Vui lòng gửi lại mã.")

    if not provider.check(record, clean_code):
        record.attempt_count += 1
        exhausted = record.attempt_count >= OTP_MAX_ATTEMPTS
        if exhausted:
            record.is_used = True
        db.commit()
        if exhausted:
            raise HTTPException(
                429,
                "Bạn đã nhập sai OTP quá 5 lần. Vui lòng yêu cầu gửi lại mã mới.",
            )
        remaining = OTP_MAX_ATTEMPTS - record.attempt_count
        raise HTTPException(
            400, f"Mã OTP không chính xác. Bạn còn {remaining} lần thử."
        )

    record.is_used = True
    db.commit()
    return record
