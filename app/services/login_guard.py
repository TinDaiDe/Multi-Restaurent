"""Lockout uses both identifier and account identity, never non-unique display names."""

import hashlib
from datetime import timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.model.entities import User, UserStatus, utcnow
from app.model.operations import LoginAttempt
from app.services.auth import issue_scoped_token, verify_password
from app.services.phone import is_phone_like, normalize_phone


class LoginGuard:
    @staticmethod
    def authenticate(db, identifier, password, max_attempts=5, lock_minutes=15):
        lookup = (
            normalize_phone(identifier)
            if is_phone_like(identifier)
            else identifier.strip()
        )
        user = db.scalar(
            select(User)
            .where(
                or_(
                    func.lower(User.email) == lookup.lower(),
                    User.phone == lookup,
                )
            )
            .with_for_update()
        )
        keys = {"identifier:" + hashlib.sha256(lookup.lower().encode()).hexdigest()}
        if user:
            keys.add(f"user:{user.id}")
        rows = []
        insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
        now = utcnow()
        for key in sorted(keys):
            db.execute(
                insert(LoginAttempt)
                .values(identifier=key, failed_count=0)
                .on_conflict_do_nothing(index_elements=[LoginAttempt.identifier])
            )
            attempt = db.scalar(
                select(LoginAttempt)
                .where(LoginAttempt.identifier == key)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if attempt.locked_until:
                until = attempt.locked_until
                if until.tzinfo is None:
                    until = until.replace(tzinfo=timezone.utc)
                if until > now:
                    raise HTTPException(
                        429, "Tài khoản tạm khóa đăng nhập. Vui lòng thử lại sau."
                    )
                attempt.failed_count, attempt.locked_until = 0, None
            rows.append(attempt)
        if user is None or not verify_password(password, user.password_hash):
            locked = False
            for attempt in rows:
                attempt.failed_count += 1
                attempt.updated_at = now
                if attempt.failed_count >= max_attempts:
                    attempt.locked_until = now + timedelta(minutes=lock_minutes)
                    locked = True
            db.commit()
            raise HTTPException(
                429 if locked else 401,
                (
                    "Tài khoản tạm khóa đăng nhập."
                    if locked
                    else "Tài khoản hoặc mật khẩu không chính xác."
                ),
                headers={"WWW-Authenticate": "Bearer"},
            )
        if user.status != UserStatus.ACTIVE:
            if user.status == UserStatus.UNVERIFIED:
                raise HTTPException(
                    403,
                    {
                        "message": "Tài khoản chưa xác thực số điện thoại. Vui lòng nhập mã OTP.",
                        "account_status": user.status.value,
                        "phone_number": user.phone,
                        "next_action": "VERIFY_OTP",
                    },
                )
            if user.status == UserStatus.PENDING_APPROVAL:
                raise HTTPException(
                    403,
                    {
                        "message": "Hồ sơ đối tác đang chờ quản trị viên xét duyệt.",
                        "account_status": user.status.value,
                        "phone_number": user.phone,
                    },
                )
            if user.status == UserStatus.REJECTED:
                reason = user.reject_reason or "Hồ sơ chưa đạt yêu cầu."
                raise HTTPException(
                    403,
                    {
                        "message": f"Hồ sơ đối tác bị từ chối: {reason}",
                        "account_status": user.status.value,
                        "phone_number": user.phone,
                        "role": user.role.value,
                        "reject_reason": user.reject_reason,
                        "resubmit_token": issue_scoped_token(
                            user.id, "kyc-resubmit-v1", ttl_seconds=1800
                        ),
                    },
                )
            raise HTTPException(
                403,
                {
                    "message": "Tài khoản đã bị tạm khóa. Vui lòng liên hệ quản trị viên.",
                    "account_status": user.status.value,
                },
            )
        reset_keys = {f"user:{user.id}"}
        reset_keys.update(
            "identifier:" + hashlib.sha256(value.lower().encode()).hexdigest()
            for value in (user.email, user.phone)
            if value
        )
        db.execute(delete(LoginAttempt).where(LoginAttempt.identifier.in_(reset_keys)))
        db.commit()
        return user
