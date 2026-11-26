"""Lockout uses both identifier and account identity, never non-unique display names."""

import hashlib
from datetime import timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.model.entities import User, UserStatus, utcnow
from app.model.operations import LoginAttempt
from app.services.auth import verify_password


class LoginGuard:
    @staticmethod
    def authenticate(db, identifier, password, max_attempts=5, lock_minutes=15):
        user = db.scalar(
            select(User)
            .where(
                or_(
                    func.lower(User.email) == identifier.lower(),
                    User.phone == identifier,
                )
            )
            .with_for_update()
        )
        keys = {"identifier:" + hashlib.sha256(identifier.lower().encode()).hexdigest()}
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
            raise HTTPException(403, "Tài khoản đang chờ duyệt hoặc đã bị khóa.")
        reset_keys = {f"user:{user.id}"}
        reset_keys.update(
            "identifier:" + hashlib.sha256(value.lower().encode()).hexdigest()
            for value in (user.email, user.phone)
        )
        db.execute(delete(LoginAttempt).where(LoginAttempt.identifier.in_(reset_keys)))
        db.commit()
        return user
