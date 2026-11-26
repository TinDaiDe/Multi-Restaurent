"""Optional maintenance runner. No open DB transaction spans a timer wait."""

import logging
import os
from sqlalchemy import delete, select, text
from app.model.database import SessionLocal
from app.model.entities import User, UserRole, UserStatus, utcnow
from app.model.operations import PaymentIntent

log = logging.getLogger(__name__)


class MaintenanceService:
    @staticmethod
    def run_once(factory=SessionLocal, actor_id=None):
        from app.services.admin import auto_expire_pending_orders

        with factory() as db:
            # Lock an independent connection for this cycle; order services commit per order.
            guard = None
            if db.bind.dialect.name == "postgresql":
                guard = db.get_bind().engine.connect()
                if not guard.scalar(text("SELECT pg_try_advisory_lock(54752201)")):
                    guard.close()
                    return {"skipped": True}
            try:
                result = {
                    "expired_count": 0,
                    "expired_order_ids": [],
                    "deleted_payment_intents": 0,
                }
                stmt = select(User).where(
                    User.role == UserRole.ADMIN, User.status == UserStatus.ACTIVE
                )
                if actor_id is not None:
                    stmt = stmt.where(User.id == actor_id)
                actor = db.scalar(stmt.order_by(User.id).limit(1))
                if actor:
                    result.update(auto_expire_pending_orders(db, actor))
                else:
                    log.warning(
                        "Pending-order expiry skipped: no active maintenance admin."
                    )
                removed = db.execute(
                    delete(PaymentIntent).where(
                        PaymentIntent.used_order_id.is_(None),
                        PaymentIntent.expires_at <= utcnow(),
                    )
                )
                result["deleted_payment_intents"] = removed.rowcount
                db.commit()
                return result
            finally:
                if guard is not None:
                    guard.execute(text("SELECT pg_advisory_unlock(54752201)"))
                    guard.close()

    @staticmethod
    async def serve(stop):
        import asyncio

        raw = os.getenv("MAINTENANCE_INTERVAL_SECONDS", "30")
        try:
            interval = max(1, int(raw))
            actor = (
                int(os.environ["MAINTENANCE_ACTOR_ID"])
                if os.getenv("MAINTENANCE_ACTOR_ID")
                else None
            )
        except ValueError:
            log.error("Invalid maintenance interval or actor ID; worker disabled.")
            return
        while not stop.is_set():
            try:
                await asyncio.to_thread(MaintenanceService.run_once, actor_id=actor)
            except Exception:
                log.exception(
                    "Maintenance cycle failed; changes in the failing transaction rolled back."
                )
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
