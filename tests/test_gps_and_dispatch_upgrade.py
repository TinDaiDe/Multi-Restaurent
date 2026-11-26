"""Comprehensive SQLite regression tests for GPS logging, PostGIS spatial dispatch,
realtime WebSockets (/ws/driver/live, /ws/orders/{id}/tracking, /ws/admin/dispatch-map),
route history RBAC, COD R_saved preservation, and Leaflet map UI markers."""

from __future__ import annotations

from contextlib import contextmanager
from decimal import Decimal
import time

from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, String, create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.model.customer import CartItem, Voucher  # noqa: F401
from app.model.database import Base, get_db
from app.model.entities import (
    Delivery,
    DeliveryStatus,
    Driver,
    FoodItem,
    Menu,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Restaurant,
    User,
    UserRole,
    UserStatus,
    VehicleType,
    Wallet,
    WalletOwner,
    utcnow,
)
from app.model.operations import (
    AuditLog,
    DriverLocationLog,
    DriverOffer,
    FeeSettings,
    LoginAttempt,
    OrderReview,
    RevokedToken,
    SystemConfig,
    UploadedFile,
)  # noqa: F401
from app.services.auth import hash_password, issue_token
from mainsever import app
from Routers import AdminAPI, CustomerAPI, DriverAPI

SYSTEM_CONFIG_SEED = [
    ("MAX_DISPATCH_RADIUS_KM", "3.0", "km", "Bán kính quét tài xế chuẩn"),
    ("FALLBACK_DISPATCH_RADIUS_KM", "5.0", "km", "Bán kính mở rộng dự phòng"),
    ("DRIVER_OFFER_TIMEOUT_SEC", "30", "giây", "Thời gian đếm ngược nhận cuốc"),
    ("MAX_DISPATCH_RETRY_COUNT", "3", "lần", "Số lần phát sóng tối đa"),
    ("DRIVER_GPS_INTERVAL_SEC", "10", "giây", "Chu kỳ gửi GPS"),
    ("GEOFENCE_ARRIVAL_RADIUS_M", "250", "mét", "Ngưỡng geofence điểm lấy/giao"),
    ("MAX_PLAUSIBLE_SPEED_KMH", "150", "km/h", "Ngưỡng tốc độ nghi vấn nhảy tọa độ"),
]


@contextmanager
def gps_test_harness(monkeypatch, tmp_path):
    @compiles(JSONB, "sqlite")
    def _compile_jsonb_sqlite(_element, _compiler, **_kw):
        return "JSON"

    @compiles(BigInteger, "sqlite")
    def _compile_bigint_sqlite(_element, _compiler, **_kw):
        return "INTEGER"

    monkeypatch.setenv("AUTH_SECRET", "gps-upgrade-test-secret-key-at-least-32-chars")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))

    saved_cols = []
    for model_cls, col_name in (
        (Restaurant, "geom"),
        (Driver, "geom"),
        (Order, "delivery_geom"),
    ):
        col = model_cls.__table__.c[col_name]
        saved_cols.append((col, col.type, col.computed))
        col.type = String()
        col.computed = None

    sqlite_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    try:
        Base.metadata.create_all(bind=sqlite_engine)
        SessionTesting = sessionmaker(
            autocommit=False, autoflush=False, bind=sqlite_engine
        )

        with SessionTesting() as db:
            db.add(FeeSettings(id=1))
            for key, val, unit, desc in SYSTEM_CONFIG_SEED:
                db.add(SystemConfig(key=key, value=val, unit=unit, description=desc))
            db.commit()

        def override_get_db():
            with SessionTesting() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        monkeypatch.setattr(DriverAPI, "SessionLocal", SessionTesting)
        monkeypatch.setattr(CustomerAPI, "SessionLocal", SessionTesting)
        monkeypatch.setattr(AdminAPI, "SessionLocal", SessionTesting)

        with TestClient(app) as client:
            yield client, SessionTesting
    finally:
        app.dependency_overrides.clear()
        for col, col_type, comp in saved_cols:
            col.type = col_type
            col.computed = comp
        sqlite_engine.dispose()


def _seed_actors_and_restaurant(db):
    pwd = hash_password("Secret123!")
    admin = User(
        full_name="Admin GPS",
        email="admin_gps@labep.vn",
        phone="0900000001",
        password_hash=pwd,
        role=UserRole.ADMIN,
        status=UserStatus.ACTIVE,
    )
    merchant_user = User(
        full_name="Merchant GPS",
        email="merchant_gps@labep.vn",
        phone="0900000002",
        password_hash=pwd,
        role=UserRole.RESTAURANT_MANAGER,
        status=UserStatus.ACTIVE,
    )
    customer = User(
        full_name="Customer GPS",
        email="customer_gps@labep.vn",
        phone="0900000003",
        password_hash=pwd,
        role=UserRole.CUSTOMER,
        status=UserStatus.ACTIVE,
    )
    other_customer = User(
        full_name="Other Customer",
        email="other_cust@labep.vn",
        phone="0900000004",
        password_hash=pwd,
        role=UserRole.CUSTOMER,
        status=UserStatus.ACTIVE,
    )
    drv_user_a = User(
        full_name="Driver Alpha",
        email="driver_a@labep.vn",
        phone="0900000005",
        password_hash=pwd,
        role=UserRole.DRIVER,
        status=UserStatus.ACTIVE,
    )
    drv_user_b = User(
        full_name="Driver Beta",
        email="driver_b@labep.vn",
        phone="0900000006",
        password_hash=pwd,
        role=UserRole.DRIVER,
        status=UserStatus.ACTIVE,
    )
    db.add_all([admin, merchant_user, customer, other_customer, drv_user_a, drv_user_b])
    db.flush()

    restaurant = Restaurant(
        owner_id=merchant_user.id,
        name="Bếp Quận 7 GPS",
        slug="bep-quan-7-gps",
        phone="0900000099",
        address="19 Nguyễn Hữu Thọ, Quận 7",
        latitude=Decimal("10.7326000"),
        longitude=Decimal("106.6998000"),
        max_delivery_radius_km=Decimal("8.00"),
        is_active=True,
        is_open=True,
    )
    db.add(restaurant)
    db.flush()

    menu = Menu(
        restaurant_id=restaurant.id, name="Món chính", display_order=1, is_active=True
    )
    db.add(menu)
    db.flush()

    dish = FoodItem(
        restaurant_id=restaurant.id,
        menu_id=menu.id,
        name="Cơm Gà Nướng",
        base_price=Decimal("100000.00"),
        is_available=True,
        is_active=True,
    )
    db.add(dish)

    driver_a = Driver(
        user_id=drv_user_a.id,
        vehicle_type=VehicleType.MOTORBIKE,
        license_plate="59C1-11111",
        is_online=True,
        is_busy=False,
        rating_avg=Decimal("4.95"),
        rating_count=20,
    )
    driver_b = Driver(
        user_id=drv_user_b.id,
        vehicle_type=VehicleType.MOTORBIKE,
        license_plate="59C1-22222",
        is_online=True,
        is_busy=False,
        rating_avg=Decimal("4.80"),
        rating_count=10,
    )
    db.add_all([driver_a, driver_b])
    db.flush()

    db.add_all(
        [
            Wallet(
                user_id=drv_user_a.id,
                owner_type=WalletOwner.DRIVER,
                balance=Decimal("500000.00"),
                locked_balance=Decimal("0.00"),
                min_required_balance=Decimal("100000.00"),
            ),
            Wallet(
                user_id=drv_user_b.id,
                owner_type=WalletOwner.DRIVER,
                balance=Decimal("500000.00"),
                locked_balance=Decimal("0.00"),
                min_required_balance=Decimal("100000.00"),
            ),
            Wallet(
                user_id=merchant_user.id,
                owner_type=WalletOwner.RESTAURANT,
                balance=Decimal("0.00"),
                locked_balance=Decimal("0.00"),
                min_required_balance=Decimal("0.00"),
            ),
            Wallet(
                user_id=customer.id,
                owner_type=WalletOwner.CUSTOMER,
                balance=Decimal("1000000.00"),
                locked_balance=Decimal("0.00"),
                min_required_balance=Decimal("0.00"),
            ),
        ]
    )
    db.commit()
    return {
        "admin": admin,
        "merchant_user": merchant_user,
        "customer": customer,
        "other_customer": other_customer,
        "drv_user_a": drv_user_a,
        "drv_user_b": drv_user_b,
        "driver_a": driver_a,
        "driver_b": driver_b,
        "restaurant": restaurant,
        "dish": dish,
    }


def _create_cod_order(
    db,
    *,
    code: str,
    customer_id: int,
    restaurant_id: int,
    dish_id: int,
    status: OrderStatus = OrderStatus.READY_FOR_PICKUP,
    with_delivery: bool = True,
) -> Order:
    order = Order(
        order_code=code,
        customer_id=customer_id,
        restaurant_id=restaurant_id,
        status=status,
        payment_method=PaymentMethod.COD,
        payment_status=PaymentStatus.UNPAID,
        subtotal_amount=Decimal("100000.00"),
        delivery_fee=Decimal("20000.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("120000.00"),
        restaurant_commission_rate=Decimal("0.1500"),
        driver_commission_rate=Decimal("0.1000"),
        delivery_address="123 Lê Văn Lương, Quận 7",
        delivery_latitude=Decimal("10.7450000"),
        delivery_longitude=Decimal("106.7100000"),
    )
    db.add(order)
    db.flush()
    db.add(
        OrderItem(
            order_id=order.id,
            food_item_id=dish_id,
            item_name_snapshot="Cơm Gà Nướng",
            unit_price=Decimal("100000.00"),
            quantity=1,
            line_total=Decimal("100000.00"),
        )
    )
    db.add(
        Payment(
            order_id=order.id,
            payer_id=customer_id,
            transaction_ref=f"TXN-{code}",
            method=PaymentMethod.COD,
            status=PaymentStatus.UNPAID,
            amount=Decimal("120000.00"),
        )
    )
    if with_delivery:
        db.add(
            Delivery(
                order_id=order.id,
                status=DeliveryStatus.BROADCASTING,
                distance_km=Decimal("1.80"),
                shipping_fee=Decimal("20000.00"),
                driver_net_earning=Decimal("18000.00"),
            )
        )
    db.commit()
    return order


def _auth(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user_id)}"}


def test_driver_location_logging_telemetry_and_anomaly_flag(monkeypatch, tmp_path):
    with gps_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_actors_and_restaurant(db)
            drv_user_a_id = actors["drv_user_a"].id
            driver_a_id = actors["driver_a"].id
            cust_id = actors["customer"].id
            rest_id = actors["restaurant"].id
            dish_id = actors["dish"].id
            order = _create_cod_order(
                db,
                code="ORD-GPS-LOG-01",
                customer_id=cust_id,
                restaurant_id=rest_id,
                dish_id=dish_id,
                status=OrderStatus.READY_FOR_PICKUP,
            )
            order_id = order.id

        hdr_drv = _auth(drv_user_a_id)
        # First valid GPS right next to restaurant (~110m -> inside 250m pickup geofence)
        r1 = client.post(
            "/api/v1/driver/location",
            headers=hdr_drv,
            json={
                "latitude": 10.7335,
                "longitude": 106.7000,
                "heading": 45.0,
                "speed_kmh": 24.0,
                "accuracy_m": 6.5,
            },
        )
        assert r1.status_code == 200, r1.text
        b1 = r1.json()
        assert b1["gps_telemetry"]["heading"] == 45.0
        assert b1["gps_telemetry"]["speed_kmh"] == 24.0
        assert b1["gps_telemetry"]["accuracy_m"] == 6.5
        assert b1["gps_telemetry"]["is_anomaly"] is False

        # Accept the offered order so subsequent GPS updates compute geofence + ETA + order_id logs
        r_acc = client.post(
            f"/api/v1/driver/orders/{order_id}/response",
            headers=hdr_drv,
            json={"action": "ACCEPT"},
        )
        assert r_acc.status_code == 200, r_acc.text

        r2 = client.post(
            "/api/v1/driver/location",
            headers=hdr_drv,
            json={
                "latitude": 10.7336,
                "longitude": 106.7001,
                "heading": 60.0,
                "speed_kmh": 26.0,
                "accuracy_m": 5.0,
            },
        )
        assert r2.status_code == 200, r2.text
        t2 = r2.json()["gps_telemetry"]
        assert t2["active_order_id"] == order_id
        assert t2["within_pickup_geofence"] is True
        assert t2["within_dropoff_geofence"] is False
        assert isinstance(t2["eta_minutes"], int) and t2["eta_minutes"] >= 1
        assert t2["is_anomaly"] is False

        # Sudden impossible teleport to (0.0, 0.0) -> HTTP 200, is_anomaly=True
        r3 = client.post(
            "/api/v1/driver/location",
            headers=hdr_drv,
            json={"latitude": 0.0, "longitude": 0.0},
        )
        assert r3.status_code == 200, r3.text
        t3 = r3.json()["gps_telemetry"]
        assert t3["is_anomaly"] is True

        with SessionTesting() as db:
            logs = list(
                db.scalars(
                    select(DriverLocationLog)
                    .where(DriverLocationLog.driver_id == driver_a_id)
                    .order_by(DriverLocationLog.id.asc())
                )
            )
            assert len(logs) == 3
            assert logs[0].order_id is None and logs[0].is_anomaly is False
            assert logs[1].order_id == order_id and logs[1].is_anomaly is False
            assert logs[2].order_id == order_id and logs[2].is_anomaly is True


def test_spatial_dispatch_tiers_and_config(monkeypatch, tmp_path):
    with gps_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_actors_and_restaurant(db)
            drv_a_id = actors["drv_user_a"].id
            drv_b_id = actors["drv_user_b"].id
            order = _create_cod_order(
                db,
                code="ORD-DISPATCH-01",
                customer_id=actors["customer"].id,
                restaurant_id=actors["restaurant"].id,
                dish_id=actors["dish"].id,
                status=OrderStatus.READY_FOR_PICKUP,
            )
            order_id = order.id

        hdr_a = _auth(drv_a_id)
        hdr_b = _auth(drv_b_id)

        r_cfg = client.get("/api/v1/driver/dispatch-config", headers=hdr_a)
        assert r_cfg.status_code == 200, r_cfg.text
        assert r_cfg.json() == {
            "max_dispatch_radius_km": 3.0,
            "fallback_dispatch_radius_km": 5.0,
            "driver_offer_timeout_sec": 30,
            "max_dispatch_retry_count": 3,
            "driver_gps_interval_sec": 10,
            "geofence_arrival_radius_m": 250.0,
            "max_plausible_speed_kmh": 150.0,
        }

        # Driver B at ~6.5 km north (10.7912, 106.6998) -> outside 5.0 km -> NO offers
        r_b = client.post(
            "/api/v1/driver/location",
            headers=hdr_b,
            json={"latitude": 10.7912, "longitude": 106.6998},
        )
        assert r_b.status_code == 200
        assert r_b.json()["offers"] == []

        # Driver A at ~4.0 km north (10.7686, 106.6998) -> fallback tier (3km < d <= 5km)
        r_a = client.post(
            "/api/v1/driver/location",
            headers=hdr_a,
            json={"latitude": 10.7686, "longitude": 106.6998},
        )
        assert r_a.status_code == 200
        offers_a = r_a.json()["offers"]
        assert len(offers_a) == 1
        assert offers_a[0]["order_id"] == order_id
        assert offers_a[0]["dispatch_radius_tier"] == "5km_fallback"
        assert 3.0 < offers_a[0]["distance_to_pickup_km"] <= 5.0

        # If Driver A moves out to ~6.5 km before accepting, ACCEPT returns 409
        client.post(
            "/api/v1/driver/location",
            headers=hdr_a,
            json={"latitude": 10.7912, "longitude": 106.6998},
        )
        r_acc = client.post(
            f"/api/v1/driver/orders/{order_id}/response",
            headers=hdr_a,
            json={"action": "ACCEPT"},
        )
        assert r_acc.status_code == 409


def test_route_history_rbac_and_terminal_privacy(monkeypatch, tmp_path):
    with gps_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_actors_and_restaurant(db)
            cust_id = actors["customer"].id
            other_cust_id = actors["other_customer"].id
            drv_a_id = actors["drv_user_a"].id
            drv_b_id = actors["drv_user_b"].id
            admin_id = actors["admin"].id
            order = _create_cod_order(
                db,
                code="ORD-ROUTE-01",
                customer_id=cust_id,
                restaurant_id=actors["restaurant"].id,
                dish_id=actors["dish"].id,
                status=OrderStatus.READY_FOR_PICKUP,
            )
            order_id = order.id

        hdr_drv_a = _auth(drv_a_id)
        hdr_drv_b = _auth(drv_b_id)
        hdr_cust = _auth(cust_id)
        hdr_other = _auth(other_cust_id)
        hdr_admin = _auth(admin_id)

        client.post(
            "/api/v1/driver/location",
            headers=hdr_drv_a,
            json={"latitude": 10.7330, "longitude": 106.7000},
        )
        assert (
            client.post(
                f"/api/v1/driver/orders/{order_id}/response",
                headers=hdr_drv_a,
                json={"action": "ACCEPT"},
            ).status_code
            == 200
        )
        assert (
            client.patch(
                f"/api/v1/driver/orders/{order_id}/step",
                headers=hdr_drv_a,
                json={"step": "ARRIVED_AT_STORE"},
            ).status_code
            == 200
        )
        assert (
            client.patch(
                f"/api/v1/driver/orders/{order_id}/step",
                headers=hdr_drv_a,
                json={"step": "PICKED_UP"},
            ).status_code
            == 200
        )

        # Driver logs 2 points while DELIVERING
        client.post(
            "/api/v1/driver/location",
            headers=hdr_drv_a,
            json={"latitude": 10.7360, "longitude": 106.7030},
        )
        client.post(
            "/api/v1/driver/location",
            headers=hdr_drv_a,
            json={"latitude": 10.7400, "longitude": 106.7060},
        )

        for hdr in (hdr_cust, hdr_drv_a, hdr_admin):
            resp = client.get(f"/api/v1/orders/{order_id}/route-history", headers=hdr)
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["total_points"] >= 2
            assert len(body["breadcrumbs"]) == body["total_points"]
            assert body["current_driver"]["latitude"] == 10.74
            assert body["current_driver"]["longitude"] == 106.706

        # RBAC: unrelated customer or driver receives 404
        assert (
            client.get(
                f"/api/v1/orders/{order_id}/route-history", headers=hdr_other
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/orders/{order_id}/route-history", headers=hdr_drv_b
            ).status_code
            == 404
        )

        # Complete order -> archived breadcrumbs stay readable while live coords become None
        r_comp = client.post(
            f"/api/v1/driver/orders/{order_id}/complete",
            headers=hdr_drv_a,
            json={"cod_collected": True},
        )
        assert r_comp.status_code == 200, r_comp.text
        r_done = client.get(
            f"/api/v1/orders/{order_id}/route-history", headers=hdr_cust
        )
        assert r_done.status_code == 200
        done_body = r_done.json()
        assert done_body["internal_status"] == "COMPLETED"
        assert done_body["total_points"] >= 2
        assert done_body["current_driver"]["latitude"] is None
        assert done_body["current_driver"]["longitude"] is None


def test_realtime_websockets_driver_customer_admin(monkeypatch, tmp_path):
    with gps_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_actors_and_restaurant(db)
            merchant_id = actors["merchant_user"].id
            cust_id = actors["customer"].id
            drv_a_id = actors["drv_user_a"].id
            admin_id = actors["admin"].id
            order = _create_cod_order(
                db,
                code="ORD-WS-01",
                customer_id=cust_id,
                restaurant_id=actors["restaurant"].id,
                dish_id=actors["dish"].id,
                status=OrderStatus.PENDING_CONFIRMATION,
                with_delivery=False,
            )
            order_id = order.id

        tok_drv = issue_token(drv_a_id)
        tok_cust = issue_token(cust_id)
        tok_adm = issue_token(admin_id)
        hdr_drv = {"Authorization": f"Bearer {tok_drv}"}
        hdr_merch = _auth(merchant_id)

        # Put driver online with fresh GPS ~0.3 km from restaurant before WS connect
        assert (
            client.post(
                "/api/v1/driver/location",
                headers=hdr_drv,
                json={"latitude": 10.7330, "longitude": 106.7000},
            ).status_code
            == 200
        )

        with client.websocket_connect("/ws/driver/live") as drv_ws:
            drv_ws.send_json({"token": tok_drv})
            hello = drv_ws.receive_json()
            assert hello["event"] == "CONNECTED"
            assert hello["offers"] == []
            assert hello["config"]["driver_offer_timeout_sec"] == 30

            drv_ws.send_json({"type": "PING"})
            assert drv_ws.receive_json()["event"] == "PONG"

            # Merchant marks order READY -> driver WS immediately receives NEW_OFFER
            r_ready = client.post(
                f"/api/v1/merchant/orders/{order_id}/ready", headers=hdr_merch
            )
            assert r_ready.status_code == 200, r_ready.text

            new_offer_msg = drv_ws.receive_json()
            assert new_offer_msg["event"] == "NEW_OFFER"
            assert any(o["order_id"] == order_id for o in new_offer_msg["offers"])

            # Driver accepts and transitions ARRIVED_AT_STORE -> PICKED_UP
            assert (
                client.post(
                    f"/api/v1/driver/orders/{order_id}/response",
                    headers=hdr_drv,
                    json={"action": "ACCEPT"},
                ).status_code
                == 200
            )
            assert (
                client.patch(
                    f"/api/v1/driver/orders/{order_id}/step",
                    headers=hdr_drv,
                    json={"step": "ARRIVED_AT_STORE"},
                ).status_code
                == 200
            )
            assert (
                client.patch(
                    f"/api/v1/driver/orders/{order_id}/step",
                    headers=hdr_drv,
                    json={"step": "PICKED_UP"},
                ).status_code
                == 200
            )

            with client.websocket_connect(
                f"/ws/orders/{order_id}/tracking"
            ) as cust_ws, client.websocket_connect("/ws/admin/dispatch-map") as adm_ws:
                cust_ws.send_json({"token": tok_cust})
                init_cust = cust_ws.receive_json()
                assert init_cust["event"] == "TRACKING_UPDATED"
                assert init_cust["pickup"]["name"] == "Bếp Quận 7 GPS"

                adm_ws.send_json({"token": tok_adm})
                init_adm = adm_ws.receive_json()
                assert init_adm["event"] == "MAP_SNAPSHOT"
                assert init_adm["dispatch_config"]["max_dispatch_radius_km"] == 3.0

                t_start = time.monotonic()
                drv_ws.send_json(
                    {
                        "type": "GPS_UPDATE",
                        "latitude": 10.7399,
                        "longitude": 106.7055,
                        "heading": 90.0,
                        "speed_kmh": 28.0,
                        "accuracy_m": 8.0,
                    }
                )
                ack = drv_ws.receive_json()
                assert ack["event"] == "LOCATION_ACK"
                assert ack["gps_telemetry"]["active_order_id"] == order_id

                # Customer WS wakes within < 1.0s with updated driver coords, breadcrumbs & ETA
                cust_update = None
                for _ in range(5):
                    frame = cust_ws.receive_json()
                    if frame.get("driver", {}).get("latitude") == 10.7399:
                        cust_update = frame
                        break
                elapsed = time.monotonic() - t_start
                assert cust_update is not None
                assert (
                    elapsed < 1.0
                ), f"Customer WS wakeup took {elapsed:.3f}s (>= 1.0s)"
                assert cust_update["remaining_distance_km"] is not None
                assert cust_update["eta_minutes"] >= 1
                assert len(cust_update["breadcrumbs"]) >= 1

                # Admin WS receives DRIVER_LOCATION_UPDATED
                adm_update = None
                for _ in range(5):
                    frame = adm_ws.receive_json()
                    if (
                        frame.get("event") == "DRIVER_LOCATION_UPDATED"
                        and frame["driver"]["latitude"] == 10.7399
                    ):
                        adm_update = frame
                        break
                assert adm_update is not None


def test_cod_r_saved_preserved_on_complete_and_admin_cancel(monkeypatch, tmp_path):
    with gps_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_actors_and_restaurant(db)
            drv_a_id = actors["drv_user_a"].id
            admin_id = actors["admin"].id
            cust_id = actors["customer"].id
            rest_id = actors["restaurant"].id
            dish_id = actors["dish"].id
            o1 = _create_cod_order(
                db,
                code="ORD-COD-COMP",
                customer_id=cust_id,
                restaurant_id=rest_id,
                dish_id=dish_id,
                status=OrderStatus.READY_FOR_PICKUP,
            )
            o2 = _create_cod_order(
                db,
                code="ORD-COD-CANC",
                customer_id=cust_id,
                restaurant_id=rest_id,
                dish_id=dish_id,
                status=OrderStatus.READY_FOR_PICKUP,
            )
            o1_id, o2_id = o1.id, o2.id

        hdr_drv = _auth(drv_a_id)
        hdr_adm = _auth(admin_id)
        client.post(
            "/api/v1/driver/location",
            headers=hdr_drv,
            json={"latitude": 10.7330, "longitude": 106.7000},
        )

        # Order 1: Accept -> step -> complete (preserving R_saved)
        assert (
            client.post(
                f"/api/v1/driver/orders/{o1_id}/response",
                headers=hdr_drv,
                json={"action": "ACCEPT"},
            ).status_code
            == 200
        )
        with SessionTesting() as db:
            w = db.scalar(select(Wallet).where(Wallet.user_id == drv_a_id))
            d1 = db.scalar(select(Delivery).where(Delivery.order_id == o1_id))
            r_saved_1 = d1.cod_reserved_amount
            assert r_saved_1 == Decimal("102000.00")
            assert w.locked_balance == r_saved_1
            assert d1.cod_reserve_released_at is None

        assert (
            client.patch(
                f"/api/v1/driver/orders/{o1_id}/step",
                headers=hdr_drv,
                json={"step": "ARRIVED_AT_STORE"},
            ).status_code
            == 200
        )
        assert (
            client.patch(
                f"/api/v1/driver/orders/{o1_id}/step",
                headers=hdr_drv,
                json={"step": "PICKED_UP"},
            ).status_code
            == 200
        )
        r_comp1 = client.post(
            f"/api/v1/driver/orders/{o1_id}/complete",
            headers=hdr_drv,
            json={"cod_collected": True},
        )
        assert r_comp1.status_code == 200, r_comp1.text
        assert r_comp1.json()["idempotent"] is False

        with SessionTesting() as db:
            w = db.scalar(select(Wallet).where(Wallet.user_id == drv_a_id))
            d1 = db.scalar(select(Delivery).where(Delivery.order_id == o1_id))
            assert w.locked_balance == Decimal("0.00")
            assert d1.cod_reserve_released_at is not None
            assert d1.cod_reserved_amount == r_saved_1

        r_comp2 = client.post(
            f"/api/v1/driver/orders/{o1_id}/complete",
            headers=hdr_drv,
            json={"cod_collected": True},
        )
        assert r_comp2.status_code == 200
        assert r_comp2.json()["idempotent"] is True

        # Order 2: Accept -> Admin cancel (preserving R_saved)
        client.post(
            "/api/v1/driver/location",
            headers=hdr_drv,
            json={"latitude": 10.7330, "longitude": 106.7000},
        )
        assert (
            client.post(
                f"/api/v1/driver/orders/{o2_id}/response",
                headers=hdr_drv,
                json={"action": "ACCEPT"},
            ).status_code
            == 200
        )
        with SessionTesting() as db:
            w = db.scalar(select(Wallet).where(Wallet.user_id == drv_a_id))
            d2 = db.scalar(select(Delivery).where(Delivery.order_id == o2_id))
            r_saved_2 = d2.cod_reserved_amount
            assert r_saved_2 == Decimal("102000.00")
            assert w.locked_balance == r_saved_2
            assert d2.cod_reserve_released_at is None

        r_can1 = client.post(
            f"/api/v1/admin/orders/{o2_id}/cancel",
            headers=hdr_adm,
            json={"reason": "Khach huy don"},
        )
        assert r_can1.status_code == 200, r_can1.text
        assert r_can1.json()["idempotent"] is False

        with SessionTesting() as db:
            w = db.scalar(select(Wallet).where(Wallet.user_id == drv_a_id))
            d2 = db.scalar(select(Delivery).where(Delivery.order_id == o2_id))
            assert w.locked_balance == Decimal("0.00")
            assert d2.cod_reserve_released_at is not None
            assert d2.cod_reserved_amount == r_saved_2

        r_can2 = client.post(
            f"/api/v1/admin/orders/{o2_id}/cancel",
            headers=hdr_adm,
            json={"reason": "Khach huy don"},
        )
        assert r_can2.status_code == 200
        assert r_can2.json()["idempotent"] is True


def test_map_ui_templates_contain_leaflet_markers():
    pages = [
        (
            "/driver/order-board",
            ("leaflet", "gps-map-utils.js", 'data-driver-view="board"'),
        ),
        (
            "/driver/delivery-active",
            ("leaflet", "gps-map-utils.js", 'data-driver-view="active"'),
        ),
        (
            "/tracking/ORD-2026-088",
            ("leaflet", "gps-map-utils.js", 'data-customer-view="tracking"'),
        ),
        (
            "/admin/dispatch-monitor",
            ("leaflet", "gps-map-utils.js", 'data-admin-view="map"'),
        ),
    ]
    with TestClient(app) as client:
        for path, markers in pages:
            resp = client.get(path)
            assert resp.status_code == 200, f"{path} returned {resp.status_code}"
            for marker in markers:
                assert marker in resp.text, f"{path} missing marker '{marker}'"
