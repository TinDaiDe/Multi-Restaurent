"""Optional maintenance runner. No open DB transaction spans a timer wait."""

from decimal import Decimal
import logging
import os
from sqlalchemy import delete, exists, select, text, update
from app.model.database import SessionLocal
from app.model.entities import (
    Delivery,
    DeliveryStatus,
    Order,
    User,
    UserRole,
    UserStatus,
    utcnow,
)
from app.model.operations import DriverOffer, PaymentIntent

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
                    "expired_offers": 0,
                    "redispatched_orders": [],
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
                now = utcnow()
                removed = db.execute(
                    delete(PaymentIntent).where(
                        PaymentIntent.used_order_id.is_(None),
                        PaymentIntent.expires_at <= now,
                    )
                )
                result["deleted_payment_intents"] = removed.rowcount

                from app.services import driver as driver_service, gps_hub

                expired_rows = db.execute(
                    update(DriverOffer)
                    .where(
                        DriverOffer.status == "OFFERED",
                        DriverOffer.expires_at <= now,
                    )
                    .values(status="EXPIRED")
                    .returning(DriverOffer.order_id)
                ).all()
                result["expired_offers"] = len(expired_rows)
                expired_offer_order_ids = {row[0] for row in expired_rows}

                cfg = driver_service.get_dispatch_config(db)
                max_generations = max(5, cfg["max_dispatch_retry_count"] * 2)
                active_offer_exists = exists(
                    select(DriverOffer.id).where(
                        DriverOffer.order_id == Order.id,
                        DriverOffer.status == "OFFERED",
                        DriverOffer.expires_at > now,
                    )
                )
                candidate_ids = list(
                    db.scalars(
                        select(Order.id)
                        .join(Delivery, Delivery.order_id == Order.id)
                        .where(
                            Order.driver_id.is_(None),
                            Order.status.in_(driver_service.DISPATCHABLE),
                            Delivery.driver_id.is_(None),
                            Delivery.status == DeliveryStatus.BROADCASTING,
                            Order.dispatch_generation < max_generations,
                            ~active_offer_exists,
                        )
                        .order_by(Order.created_at, Order.id)
                        .limit(50)
                    )
                )
                redispatch_targets = sorted(
                    set(candidate_ids) | expired_offer_order_ids
                )[:50]
                bumped_ids = []
                for oid in redispatch_targets:
                    order = db.scalar(
                        select(Order)
                        .where(Order.id == oid)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                    delivery = db.scalar(
                        select(Delivery)
                        .where(Delivery.order_id == oid)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                    if (
                        order is None
                        or order.driver_id is not None
                        or order.status not in driver_service.DISPATCHABLE
                        or delivery is None
                        or delivery.driver_id is not None
                        or delivery.status != DeliveryStatus.BROADCASTING
                        or order.dispatch_generation >= max_generations
                    ):
                        continue
                    has_live_offer = db.scalar(
                        select(DriverOffer.id)
                        .where(
                            DriverOffer.order_id == oid,
                            DriverOffer.status == " ",
                            DriverOffer.expires_at > now,
                        )
                        .limit(1)
                    )
                    if has_live_offer is not None:
                        continue
                    order.dispatch_generation += 1
                    base_r = float(
                        order.dispatch_radius_km or cfg["max_dispatch_radius_km"]
                    )
                    new_r = min(
                        20.0,
                        max(cfg["fallback_dispatch_radius_km"], round(base_r + 2.0, 2)),
                    )
                    order.dispatch_radius_km = Decimal(str(new_r))
                    bumped_ids.append(oid)
                db.commit()

                for oid in bumped_ids:
                    matched = driver_service.dispatch_order_to_nearby_drivers(db, oid)
                    if matched:
                        result["redispatched_orders"].append(oid)
                        for drv_id in matched:
                            gps_hub.push_to_driver_sync(
                                drv_id,
                                {
                                    "event": "NEW_OFFER",
                                    "offers": driver_service.offer_data(db, drv_id),
                                },
                            )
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
