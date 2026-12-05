"""Canonical Vietnamese phone normalization across auth, OTP, login, and KYC flows."""

import re


def normalize_phone(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Số điện thoại không hợp lệ.")
    cleaned = re.sub(r"[\s().-]", "", value.strip())
    if not re.fullmatch(r"\+?[0-9]{9,15}", cleaned):
        raise ValueError("Số điện thoại phải gồm 9–15 chữ số.")
    if cleaned.startswith("+84"):
        cleaned = "0" + cleaned[3:]
    elif re.fullmatch(r"84[0-9]{9}", cleaned):
        cleaned = "0" + cleaned[2:]
    return cleaned


def is_phone_like(value: str) -> bool:
    if not isinstance(value, str) or "@" in value:
        return False
    cleaned = re.sub(r"[\s().-]", "", value.strip())
    return bool(re.fullmatch(r"\+?[0-9]{9,15}", cleaned))


def e164(phone: str) -> str:
    canonical = normalize_phone(phone)
    if canonical.startswith("0"):
        return "+84" + canonical[1:]
    return canonical if canonical.startswith("+") else "+" + canonical
