"""Administrator operations share the driver's locked acceptance and COD reserve rules."""

from datetime import timedelta
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import func, select, update, or_, exists

from app.model.entities import (
    DeliveryStatus,
    User,
    UserRole,
    UserStatus,
    Driver,
    Restaurant,
    Menu,
    Order,
    Wallet,
    WalletOwner,
    WalletTransaction,
    PaymentMethod,
    utcnow,
)
from app.model.operations import DriverOffer
from app.services import admin, audit, driver, gps_hub, customer
from app.services.finance import cod_reserve


class AdminInterventionService:
    @staticmethod
    def eligible(db, order_id):
        order = db.get(Order, order_id)
        if not order:
            raise HTTPException(404, "Không tìm thấy đơn.")
        if order.driver_id or order.status not in driver.DISPATCHABLE:
            return {"items": [], "order_id": order.id}
        radius = float(
            order.dispatch_radius_km
            or driver.get_dispatch_config(db)["fallback_dispatch_radius_km"]
        )
        net = driver.money(
            order.delivery_fee * (1 - order.driver_commission_rate)
            + (order.driver_bonus or 0)
        )
        reserve = cod_reserve(order, net)
        busy = exists(
            select(Order.id).where(
                Order.driver_id == Driver.id, Order.status.not_in(customer.TERMINAL)
            )
        )
        filters = [
            Driver.is_online.is_(True),
            User.status == UserStatus.ACTIVE,
            User.role == UserRole.DRIVER,
            ~busy,
            Driver.current_latitude.is_not(None),
            Driver.current_longitude.is_not(None),
            Driver.last_active_at
            >= utcnow() - timedelta(seconds=driver.GPS_MAX_AGE_SECONDS),
        ]
        if reserve > 0:
            filters.extend(
                [
                    Wallet.id.is_not(None),
                    Wallet.is_locked_for_dispatch.is_(False),
                    Wallet.balance - Wallet.locked_balance >= reserve,
                    Wallet.balance - Wallet.locked_balance
                    >= Wallet.min_required_balance,
                ]
            )
        stmt = (
            select(Driver, User.full_name)
            .join(User, User.id == Driver.user_id)
            .outerjoin(Wallet, Wallet.user_id == Driver.user_id)
            .where(*filters)
        )
        if driver._is_postgres(db):
            point = func.ST_SetSRID(
                func.ST_MakePoint(
                    float(order.restaurant.longitude), float(order.restaurant.latitude)
                ),
                4326,
            )
            within, distance = driver._spatial_within_and_distance(
                db, Driver.geom, point, radius
            )
            stmt = stmt.add_columns(distance.label("distance_km")).where(within)
            total = db.scalar(select(func.count()).select_from(stmt.subquery()))
            candidates = db.execute(stmt.order_by(distance, Driver.id).limit(100)).all()
        else:
            candidates = [
                (
                    drv,
                    name,
                    customer.distance_km(
                        drv.current_latitude,
                        drv.current_longitude,
                        order.restaurant.latitude,
                        order.restaurant.longitude,
                    ),
                )
                for drv, name in db.execute(stmt).all()
            ]
            candidates = sorted(
                (r for r in candidates if r[2] <= radius), key=lambda r: (r[2], r[0].id)
            )
            total = len(candidates)
            candidates = candidates[:100]
        return {
            "items": [
                {
                    "driver_id": drv.id,
                    "name": name,
                    "distance_km": round(float(distance), 3),
                    "required_reserve": float(reserve),
                    "license_plate": drv.license_plate,
                }
                for drv, name, distance in candidates
            ],
            "total": total,
            "order_id": order.id,
            "radius_km": radius,
        }

    @classmethod
    def assign(cls, db, actor, order_id, payload):
        order = driver.locked_order(db, order_id)
        drv = db.get(Driver, payload.driver_id)
        if not drv:
            raise HTTPException(404, "Không tìm thấy tài xế.")
        if order.driver_id == drv.id and order.status not in customer.TERMINAL:
            return {"idempotent": True, "trip": driver.trip_data(order)}
        if not any(
            i["driver_id"] == drv.id for i in cls.eligible(db, order_id)["items"]
        ):
            raise HTTPException(409, "Tài xế không còn đủ điều kiện nhận đơn này.")
        offer = db.scalar(
            select(DriverOffer)
            .where(DriverOffer.order_id == order_id, DriverOffer.driver_id == drv.id)
            .with_for_update()
        )
        if offer is None:
            offer = DriverOffer(order_id=order_id, driver_id=drv.id)
            db.add(offer)
        offer.dispatch_generation = order.dispatch_generation
        offer.status = "OFFERED"
        offer.expires_at = utcnow() + timedelta(seconds=60)
        offer.responded_at = None
        db.flush()
        audit.record(
            db,
            actor.id,
            "ADMIN_MANUAL_ASSIGNMENT",
            "order",
            order_id,
            after={"driver_id": drv.id},
            reason=payload.reason,
        )
        result = driver.respond(db, drv.user, order_id, "ACCEPT", actor=actor)
        gps_hub.push_to_driver_sync(
            drv.id, {"event": "TRIP_UPDATED", "trip": result["trip"]}
        )
        return result

    @classmethod
    def redispatch(cls, db, actor, order_id, payload):
        order = driver.locked_order(db, order_id)
        delivery = driver.locked_delivery(db, order_id)
        if (
            order.driver_id
            or order.status not in driver.DISPATCHABLE
            or delivery.driver_id is not None
            or delivery.status != DeliveryStatus.BROADCASTING
        ):
            raise HTTPException(
                409, "Chỉ điều phối lại đơn chưa có tài xế và chưa lấy món."
            )
        if (
            order.dispatch_radius_km == payload.radius_km
            and order.driver_bonus == payload.bonus
        ):
            live = list(
                db.scalars(
                    select(DriverOffer.driver_id).where(
                        DriverOffer.order_id == order.id,
                        DriverOffer.status == "OFFERED",
                        DriverOffer.expires_at > utcnow(),
                    )
                )
            )
            if live:
                return {
                    "order_id": order.id,
                    "offered_driver_ids": live,
                    "idempotent": True,
                }
        order.dispatch_generation += 1
        order.dispatch_radius_km = payload.radius_km
        order.driver_bonus = payload.bonus
        candidates = cls.eligible(db, order_id)["items"]
        db.execute(
            update(DriverOffer)
            .where(DriverOffer.order_id == order.id, DriverOffer.status == "OFFERED")
            .values(status="CANCELLED")
        )
        now = utcnow()
        cfg = driver.get_dispatch_config(db)
        ids = []
        for item in candidates[
            : driver.get_dispatch_config(db)["max_dispatch_retry_count"]
        ]:
            drv_id = item["driver_id"]
            offer = db.scalar(
                select(DriverOffer)
                .where(
                    DriverOffer.order_id == order.id, DriverOffer.driver_id == drv_id
                )
                .with_for_update()
            )
            if offer is None:
                offer = DriverOffer(order_id=order.id, driver_id=drv_id)
                db.add(offer)
            offer.dispatch_generation = order.dispatch_generation
            offer.status, offer.responded_at = "OFFERED", None
            offer.expires_at = now + timedelta(seconds=cfg["driver_offer_timeout_sec"])
            ids.append(drv_id)
        audit.record(
            db,
            actor.id,
            "ADMIN_ORDER_REDISPATCHED",
            "order",
            order.id,
            after={
                "radius_km": float(payload.radius_km),
                "bonus": float(payload.bonus),
                "drivers": ids,
            },
            reason=payload.reason,
        )
        db.commit()
        for drv_id in ids:
            gps_hub.push_to_driver_sync(
                drv_id, {"event": "NEW_OFFER", "offers": driver.offer_data(db, drv_id)}
            )
        gps_hub.broadcast_admin_sync(
            {"event": "ORDER_REDISPATCHED", "order_id": order.id}
        )
        return {"order_id": order.id, "offered_driver_ids": ids, "idempotent": False}

    @staticmethod
    def change_role(db, actor, user_id, payload):
        user = db.scalar(select(User).where(User.id == user_id).with_for_update())
        if not user:
            raise HTTPException(404, "Không tìm thấy người dùng.")
        if user.id == actor.id or user.role == UserRole.ADMIN:
            raise HTTPException(
                409, "Không đổi vai trò quản trị hoặc chính mình qua chức năng này."
            )
        if user.role.value == payload.role:
            return admin.user_data(user)
        wallet = db.scalar(
            select(Wallet).where(Wallet.user_id == user.id).with_for_update()
        )
        history = db.scalar(
            select(Order.id)
            .where(
                or_(
                    Order.customer_id == user.id,
                    Order.restaurant_id.in_(
                        select(Restaurant.id).where(Restaurant.owner_id == user.id)
                    ),
                    Order.driver_id.in_(
                        select(Driver.id).where(Driver.user_id == user.id)
                    ),
                )
            )
            .limit(1)
        )
        if history or (
            wallet
            and (
                wallet.balance != 0
                or wallet.locked_balance != 0
                or db.scalar(
                    select(WalletTransaction.id)
                    .where(WalletTransaction.wallet_id == wallet.id)
                    .limit(1)
                )
            )
        ):
            raise HTTPException(
                409,
                "Tài khoản đã có giao dịch. Giữ vai trò hiện tại để bảo toàn sổ ví và lịch sử.",
            )
        before = admin.user_data(user)
        if user.restaurant:
            user.restaurant.is_open = user.restaurant.is_active = False
        if user.driver_profile:
            user.driver_profile.is_online = False
        user.role = UserRole(payload.role)
        user.status = (
            UserStatus.ACTIVE
            if user.role == UserRole.CUSTOMER
            else UserStatus.PENDING_APPROVAL
        )
        user.is_verified = user.role == UserRole.CUSTOMER
        if user.role == UserRole.DRIVER and not user.driver_profile:
            db.add(
                Driver(
                    user_id=user.id,
                    license_plate=f"NEW-{user.id}",
                    is_online=False,
                    is_busy=False,
                )
            )
        if user.role == UserRole.RESTAURANT_MANAGER and not user.restaurant:
            restaurant = Restaurant(
                owner_id=user.id,
                name=f"Quán của {user.full_name}",
                slug=f"new-{user.id}",
                phone=user.phone,
                address="Chưa cập nhật địa chỉ",
                latitude=0,
                longitude=0,
                is_active=False,
                is_open=False,
            )
            db.add(restaurant)
            db.flush()
            db.add(
                Menu(
                    restaurant_id=restaurant.id, name="Thực đơn chính", display_order=1
                )
            )
        owner = {
            UserRole.CUSTOMER: WalletOwner.CUSTOMER,
            UserRole.DRIVER: WalletOwner.DRIVER,
            UserRole.RESTAURANT_MANAGER: WalletOwner.RESTAURANT,
        }[user.role]
        if wallet is None:
            wallet = Wallet(
                user_id=user.id, owner_type=owner, balance=0, locked_balance=0
            )
            db.add(wallet)
        if wallet:
            wallet.owner_type = owner
            wallet.min_required_balance = 100000 if user.role == UserRole.DRIVER else 0
        audit.record(
            db,
            actor.id,
            "ADMIN_USER_ROLE_CHANGED",
            "user",
            user.id,
            before=before,
            after=admin.user_data(user),
            reason=payload.reason,
        )
        db.commit()
        return admin.user_data(user)
