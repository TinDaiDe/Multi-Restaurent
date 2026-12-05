"""Shared signed bearer tokens, password hashing, and role-based access control.

Supports both legacy compact HMAC tokens (issue_token) and full auth flows
(register, login, refresh, logout with revocation).
"""
import base64
from collections import OrderedDict
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import secrets
import time
from uuid import uuid4

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.model.database import get_db
from app.model.entities import User, UserRole, UserStatus
from app.model.operations import RevokedToken
from app.services import audit

bearer = HTTPBearer(auto_error=False)

PBKDF2_ITERATIONS = 260_000
SEED_BCRYPT_HASH = "$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce"
SEED_DEFAULT_PASSWORD = "12345678"
_MAX_REVOKED_CACHE = 10_000
_REVOKED_JTIS: OrderedDict[str, None] = OrderedDict()


def _remember_revoked_jti(jti: str) -> None:
    if jti in _REVOKED_JTIS:
        _REVOKED_JTIS.move_to_end(jti)
        return
    _REVOKED_JTIS[jti] = None
    while len(_REVOKED_JTIS) > _MAX_REVOKED_CACHE:
        _REVOKED_JTIS.popitem(last=False)


def _secret() -> bytes:
    secret = os.getenv("AUTH_SECRET", "")
    if len(secret) < 32:
        raise HTTPException(503, "Cần cấu hình AUTH_SECRET tối thiểu 32 ký tự.")
    return secret.encode()


def hash_password(password: str) -> str:
    if not password or len(password) < 6:
        raise ValueError("Mật khẩu phải có ít nhất 6 ký tự.")
    salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${derived.hex()}"


def verify_password(plain_password: str, password_hash: str) -> bool:
    if not plain_password or not password_hash:
        return False
    if password_hash.startswith("pbkdf2_sha256$"):
        try:
            _, iter_str, salt, digest_hex = password_hash.split("$", 3)
            iterations = int(iter_str)
            derived = hashlib.pbkdf2_hmac(
                "sha256", plain_password.encode("utf-8"), salt.encode("ascii"), iterations
            ).hex()
            return hmac.compare_digest(derived, digest_hex)
        except (ValueError, TypeError):
            return False
    if (
        password_hash == SEED_BCRYPT_HASH
        and os.getenv("APP_ENV", "").strip().lower() != "production"
    ):
        return hmac.compare_digest(plain_password, SEED_DEFAULT_PASSWORD)
    if password_hash.startswith("$2"):
        try:
            import bcrypt  # type: ignore

            return bool(bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8")))
        except Exception:
            return False
    return False


def token_jti(token: str, payload: dict | None = None) -> str:
    if payload and isinstance(payload.get("jti"), str) and payload["jti"]:
        return payload["jti"]
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:40]


def issue_scoped_token(user_id: int, purpose: str, ttl_seconds: int = 1800) -> str:
    if user_id <= 0 or not 60 <= ttl_seconds <= 86400:
        raise ValueError("user_id phải dương, thời hạn token từ 60 đến 86400 giây.")
    payload = {
        "sub": user_id,
        "exp": int(time.time()) + ttl_seconds,
        "purpose": purpose,
        "jti": uuid4().hex,
    }
    data = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).rstrip(b"=")
    signature = hmac.new(_secret(), data, hashlib.sha256).hexdigest()
    return data.decode() + "." + signature


def require_scoped_user(
    db: Session, token: str, allowed_purposes: set[str]
) -> User:
    payload = decode_signed_token(token, allowed_purposes=allowed_purposes)
    if is_token_revoked(db, payload["_jti"]):
        raise HTTPException(
            401, "Phiên xác thực đã hết hiệu lực.", headers={"WWW-Authenticate": "Bearer"}
        )
    user = db.get(User, payload["sub"])
    if user is None:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    return user


def issue_token(user_id: int, ttl_seconds: int = 3600, *, session_version: int = 0) -> str:
    if user_id <= 0 or not 1 <= ttl_seconds <= 86400:
        raise ValueError("user_id phải dương, thời hạn token từ 1 đến 86400 giây.")
    payload = {
        "sub": user_id,
        "exp": int(time.time()) + ttl_seconds,
        "purpose": "customer-api-v1",
        "jti": uuid4().hex,
        "sv": session_version,
    }
    data = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).rstrip(b"=")
    signature = hmac.new(_secret(), data, hashlib.sha256).hexdigest()
    return data.decode() + "." + signature


def issue_refresh_token(
    user_id: int, ttl_seconds: int = 7 * 86400, *, session_version: int = 0
) -> str:
    if user_id <= 0 or not 60 <= ttl_seconds <= 30 * 86400:
        raise ValueError("user_id phải dương, thời hạn refresh token từ 60 giây đến 30 ngày.")
    payload = {
        "sub": user_id,
        "exp": int(time.time()) + ttl_seconds,
        "purpose": "refresh-token-v1",
        "jti": uuid4().hex,
        "sv": session_version,
    }
    data = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).rstrip(b"=")
    signature = hmac.new(_secret(), data, hashlib.sha256).hexdigest()
    return data.decode() + "." + signature


def issue_token_pair(
    user_id: int,
    access_ttl: int = 3600,
    refresh_ttl: int = 7 * 86400,
    *,
    session_version: int = 0,
) -> dict:
    access_payload = {
        "sub": user_id,
        "exp": int(time.time()) + access_ttl,
        "purpose": "customer-api-v1",
        "jti": uuid4().hex,
        "sv": session_version,
    }
    access_data = base64.urlsafe_b64encode(json.dumps(access_payload, separators=(",", ":")).encode()).rstrip(b"=")
    access_sig = hmac.new(_secret(), access_data, hashlib.sha256).hexdigest()
    access_token = access_data.decode() + "." + access_sig
    refresh_token = issue_refresh_token(user_id, refresh_ttl, session_version=session_version)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": access_ttl,
    }


def decode_signed_token(token: str, *, allowed_purposes: set[str] | None = None) -> dict:
    secret = _secret()
    if allowed_purposes is None:
        allowed_purposes = {"customer-api-v1"}
    try:
        if not isinstance(token, str) or len(token) > 2048:
            raise ValueError
        data, signature = token.split(".")
        expected = hmac.new(secret, data.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        payload = json.loads(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)))
        if (
            payload.get("purpose") not in allowed_purposes
            or type(payload.get("sub")) is not int
            or payload["sub"] <= 0
            or type(payload.get("exp")) is not int
            or payload["exp"] <= time.time()
        ):
            raise ValueError
        jti = token_jti(token, payload)
        if jti in _REVOKED_JTIS:
            raise ValueError
        payload["_jti"] = jti
        return payload
    except (ValueError, KeyError, TypeError, UnicodeError) as exc:
        raise HTTPException(
            401, "Token không hợp lệ hoặc đã hết hạn.", headers={"WWW-Authenticate": "Bearer"}
        ) from exc


def token_user_id(token: str) -> int:
    payload = decode_signed_token(token, allowed_purposes={"customer-api-v1"})
    return payload["sub"]


def is_token_revoked(db: Session, jti: str) -> bool:
    if jti in _REVOKED_JTIS:
        return True
    try:
        found = db.scalar(select(RevokedToken.jti).where(RevokedToken.jti == jti))
        if found:
            _remember_revoked_jti(jti)
            return True
        return False
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            503, "Không thể kiểm tra trạng thái phiên đăng nhập."
        ) from exc


def revoke_token(
    db: Session | None, token: str, *, allowed_purposes: set[str] | None = None
) -> dict | bool:
    if allowed_purposes is None:
        allowed_purposes = {"customer-api-v1", "refresh-token-v1"}
    payload = decode_signed_token(token, allowed_purposes=allowed_purposes)
    jti = payload["_jti"]
    _remember_revoked_jti(jti)
    token_type = "REFRESH" if payload["purpose"] == "refresh-token-v1" else "ACCESS"
    expires_at = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
    if db is not None:
        try:
            with db.begin_nested():
                db.add(
                    RevokedToken(
                        jti=jti,
                        user_id=payload["sub"],
                        token_type=token_type,
                        expires_at=expires_at,
                    )
                )
                db.flush()
        except IntegrityError:
            return False
    return payload


def verify_ws_user(
    db: Session, token: str | None, expected_role: UserRole | None = None
) -> User:
    if not isinstance(token, str) or not token.strip():
        raise HTTPException(
            401, "Cần token xác thực.", headers={"WWW-Authenticate": "Bearer"}
        )
    payload = decode_signed_token(token, allowed_purposes={"customer-api-v1"})
    if is_token_revoked(db, payload["_jti"]):
        raise HTTPException(
            401,
            "Token đã đăng xuất hoặc bị thu hồi.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = require_role(db, payload["sub"], expected_role)
    if payload.get("sv") != (user.session_version or 0):
        raise HTTPException(
            401,
            "Phiên đăng nhập đã hết hiệu lực. Vui lòng đăng nhập lại.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def change_password(
    db: Session, user: User, current_password: str, new_password: str
) -> User:
    if not verify_password(current_password, user.password_hash):
        raise HTTPException(401, "Mật khẩu hiện tại không chính xác.")
    if hmac.compare_digest(current_password, new_password):
        raise HTTPException(422, "Mật khẩu mới phải khác mật khẩu hiện tại.")
    user.password_hash = hash_password(new_password)
    user.session_version = (user.session_version or 0) + 1
    audit.record(
        db,
        user.id,
        "USER_PASSWORD_CHANGED",
        "user",
        user.id,
        after={"session_version": user.session_version},
    )
    return user


def require_role(db: Session, user_id: int, role: UserRole | None = None, *, lock: bool = False) -> User:
    stmt = select(User).where(User.id == user_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    user = db.scalar(stmt)
    if user is None or (role is not None and user.role != role) or user.status != UserStatus.ACTIVE:
        raise HTTPException(403, "Tài khoản không hoạt động hoặc không có quyền.")
    return user


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(401, "Cần Bearer token.", headers={"WWW-Authenticate": "Bearer"})
    payload = decode_signed_token(credentials.credentials, allowed_purposes={"customer-api-v1"})
    if is_token_revoked(db, payload["_jti"]):
        raise HTTPException(401, "Token đã đăng xuất hoặc bị thu hồi.", headers={"WWW-Authenticate": "Bearer"})
    user = require_role(db, payload["sub"])
    if "sv" in payload and payload["sv"] != (user.session_version or 0):
        raise HTTPException(
            401,
            "Phiên đăng nhập đã hết hiệu lực. Vui lòng đăng nhập lại.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_customer(db: Session, user_id: int, *, lock: bool = False) -> User:
    return require_role(db, user_id, UserRole.CUSTOMER, lock=lock)


def require_merchant(db: Session, user_id: int, *, lock: bool = False) -> User:
    return require_role(db, user_id, UserRole.RESTAURANT_MANAGER, lock=lock)


def current_customer(user: User = Depends(current_user)) -> User:
    if user.role != UserRole.CUSTOMER:
        raise HTTPException(403, "Cần tài khoản CUSTOMER.")
    return user


def current_merchant(user: User = Depends(current_user)) -> User:
    if user.role != UserRole.RESTAURANT_MANAGER:
        raise HTTPException(403, "Cần tài khoản RESTAURANT_MANAGER.")
    return user


def current_driver(user: User = Depends(current_user)) -> User:
    if user.role != UserRole.DRIVER:
        raise HTTPException(403, "Cần tài khoản DRIVER.")
    return user


def current_admin(user: User = Depends(current_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(403, "Cần tài khoản ADMIN.")
    return user
