"""End-to-End (E2E) Workflow, UI Portals, Full Seeder & 500-Connection Load Tests (STT 21, 27–38, 41, 42)."""

from math import asin, cos, radians, sin, sqrt
import re

from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, String, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.model.customer import CartItem, Voucher  # noqa: F401
from app.model.database import Base, get_db
from app.model.entities import (
    Driver,
    FoodItem,
    Order,
    OrderStatus,
    Restaurant,
    User,
    UserRole,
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
    VerificationDocument,
)  # noqa: F401
from mainsever import app
from scripts.load_test import run_load_benchmark
from scripts.seed_full_data import seed_full_database


def _haversine_meters(wkt1: str | None, wkt2: str | None) -> float | None:
    if not wkt1 or not wkt2:
        return None
    m1 = re.match(r"POINT\(([-0-9.]+)\s+([-0-9.]+)\)", wkt1)
    m2 = re.match(r"POINT\(([-0-9.]+)\s+([-0-9.]+)\)", wkt2)
    if not m1 or not m2:
        return 0.0
    lon1, lat1 = map(float, m1.groups())
    lon2, lat2 = map(float, m2.groups())
    a, b, c, d = map(radians, (lat1, lon1, lat2, lon2))
    h = sin((c - a) / 2) ** 2 + cos(a) * cos(c) * sin((d - b) / 2) ** 2
    return 6371008.8 * 2 * asin(sqrt(min(1.0, max(0.0, h))))


def _st_x(wkt: str | None) -> float | None:
    if not wkt:
        return None
    m = re.match(r"POINT\(([-0-9.]+)\s+([-0-9.]+)\)", wkt)
    return float(m.group(1)) if m else None


def _st_y(wkt: str | None) -> float | None:
    if not wkt:
        return None
    m = re.match(r"POINT\(([-0-9.]+)\s+([-0-9.]+)\)", wkt)
    return float(m.group(2)) if m else None


def test_all_ui_pages_render_and_include_interactive_modules():
    """Kiểm tra toàn bộ giao diện 4 phân hệ (Customer, Restaurant, Driver, Admin) đều tải 200 OK và nhúng đủ JS."""
    pages_and_markers = [
        # Customer App (STT 27–30)
        ("/", ["customer-home.js", "customer-layout.js", "customerBottomNav"]),
        ("/restaurant/1", ["customer-layout.js", "customerBottomNav"]),
        ("/cart", ["customer-layout.js", "customerBottomNav"]),
        ("/checkout", ["customer-layout.js", "customerBottomNav"]),
        ("/tracking/ORD-2026-088", ["customer-layout.js", "customerBottomNav"]),
        ("/order-history", ["customer-layout.js", "customerBottomNav"]),
        ("/profile", ["customer-layout.js", "customerBottomNav"]),
        # Restaurant App (STT 31–34)
        ("/restaurant/orders", ["restaurant-portal.js"]),
        ("/restaurant/menu", ["restaurant-portal.js"]),
        ("/restaurant/store-info", ["restaurant-portal.js"]),
        ("/restaurant/revenue", ["restaurant-portal.js"]),
        # Driver App (STT 35–38)
        (
            "/driver/order-board",
            ["driver-portal.js", "driverBottomNav", "driverOnlineToggle"],
        ),
        ("/driver/delivery-active", ["driver-portal.js", "driverBottomNav"]),
        ("/driver/earnings", ["driver-portal.js", "driverBottomNav"]),
        # Admin App
        ("/admin/dashboard", ["admin-portal.js"]),
        ("/admin/users", ["admin-portal.js"]),
        ("/admin/orders-monitor", ["admin-portal.js"]),
        ("/admin/dispatch-monitor", ["admin-portal.js"]),
        ("/admin/billing-config", ["admin-portal.js"]),
        ("/admin/audit-logs", ["admin-portal.js"]),
    ]
    with TestClient(app) as client:
        for url, markers in pages_and_markers:
            resp = client.get(url)
            assert resp.status_code == 200, f"{url} trả mã {resp.status_code}"
            for marker in markers:
                assert marker in resp.text, f"Trang {url} thiếu marker '{marker}'"


def test_full_seeder_meets_stt21_counts(tmp_path):
    """Kiểm tra Seeder STT 21 nạp đủ >= 10 Khách hàng, >= 3 Nhà hàng, >= 5 Tài xế, >= 50 Món ăn."""

    @compiles(JSONB, "sqlite")
    def _compile_jsonb_sqlite(_element, _compiler, **_kw):
        return "JSON"

    @compiles(BigInteger, "sqlite")
    def _compile_bigint_sqlite(_element, _compiler, **_kw):
        return "INTEGER"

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

    saved_nullable = []
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if (
                col.name
                in {"delivery_addresses", "created_at", "updated_at", "currency"}
                and not col.nullable
            ):
                saved_nullable.append((col, col.nullable))
                col.nullable = True

    sqlite_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    try:
        Base.metadata.create_all(bind=sqlite_engine)
        with sqlite_engine.begin() as conn:
            from pathlib import Path

            for fname in ("002_seed_sample_data.sql", "008_seed_full_sample_data.sql"):
                raw_sql = (
                    Path(__file__).resolve().parents[1] / "migrations" / fname
                ).read_text(encoding="utf-8")
                no_comments = "\n".join(
                    ln
                    for ln in raw_sql.splitlines()
                    if not ln.lstrip().startswith("--")
                )
                no_comments = re.sub(r"::jsonb", "", no_comments)
                no_comments = re.sub(
                    r"ON CONFLICT\s*\([^)]+\)\s*DO NOTHING",
                    "",
                    no_comments,
                    flags=re.IGNORECASE,
                )
                no_comments = re.sub(
                    r"SELECT\s+setval\([^;]+;", "", no_comments, flags=re.IGNORECASE
                )
                for stmt in no_comments.split(";"):
                    clean = stmt.strip()
                    if clean:
                        conn.exec_driver_sql(clean)
        with sessionmaker(bind=sqlite_engine)() as db:
            customers = db.query(User).filter(User.role == UserRole.CUSTOMER).count()
            restaurants = db.query(Restaurant).count()
            drivers = db.query(Driver).count()
            dishes = db.query(FoodItem).count()
            assert customers >= 10, f"Số khách hàng hiện có {customers} < 10"
            assert restaurants >= 3, f"Số nhà hàng hiện có {restaurants} < 3"
            assert drivers >= 5, f"Số tài xế hiện có {drivers} < 5"
            assert dishes >= 50, f"Số món ăn hiện có {dishes} < 50"
    finally:
        for col, was_nullable in saved_nullable:
            col.nullable = was_nullable
        for col, col_type, comp in saved_cols:
            col.type = col_type
            col.computed = comp
        sqlite_engine.dispose()


def test_e2e_4_actors_full_lifecycle(monkeypatch, tmp_path):
    """Kịch bản E2E toàn trình 4 tác nhân: Customer -> Restaurant (WS) -> Driver -> Admin."""

    @compiles(JSONB, "sqlite")
    def _compile_jsonb_sqlite(_element, _compiler, **_kw):
        return "JSON"

    @compiles(BigInteger, "sqlite")
    def _compile_bigint_sqlite(_element, _compiler, **_kw):
        return "INTEGER"

    monkeypatch.setenv("AUTH_SECRET", "e2e-4-actors-secret-key-at-least-32-characters")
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
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(sqlite_engine, "connect")
    def _register_postgis_functions(dbapi_conn, _record):
        dbapi_conn.create_function("ST_DistanceSphere", 2, _haversine_meters)
        dbapi_conn.create_function("ST_X", 1, _st_x)
        dbapi_conn.create_function("ST_Y", 1, _st_y)

    try:
        Base.metadata.create_all(bind=sqlite_engine)
        SessionTesting = sessionmaker(
            autocommit=False, autoflush=False, bind=sqlite_engine
        )
        with SessionTesting() as init_db:
            init_db.add(FeeSettings(id=1))
            admin = User(
                full_name="Admin E2E",
                email="admin_e2e@labep.vn",
                phone="0900000099",
                password_hash=__import__(
                    "app.services.auth", fromlist=["hash_password"]
                ).hash_password("Admin123!"),
                role=UserRole.ADMIN,
                is_verified=True,
            )
            init_db.add(admin)
            init_db.commit()

        def override_get_db():
            with SessionTesting() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        monkeypatch.setattr("Routers.Restaurant.SessionLocal", SessionTesting)

        with TestClient(app) as client:
            # 1. Merchant đăng ký & tạo món ăn
            m_reg = client.post(
                "/api/v1/auth/register",
                json={
                    "username": "Quán E2E",
                    "email": "merchant_e2e@labep.vn",
                    "password": "Password123!",
                    "phone": "0901119999",
                    "role": "merchant",
                    "restaurant_name": "Bếp E2E",
                    "restaurant_address": "124 Nguyễn Thị Minh Khai, Q3",
                    "latitude": 10.778921,
                    "longitude": 106.691405,
                },
            )
            assert m_reg.status_code == 201
            a_login = client.post(
                "/api/v1/auth/login",
                json={"username": "admin_e2e@labep.vn", "password": "Admin123!"},
            )
            assert a_login.status_code == 200, a_login.text
            admin_headers = {
                "Authorization": f"Bearer {a_login.json()['access_token']}"
            }

            def approve_partner_with_kyc(user_id: int, doc_types: tuple[str, ...]):
                blocked = client.patch(
                    f"/api/v1/admin/users/{user_id}/status",
                    headers=admin_headers,
                    json={"status": "ACTIVE", "reason": "Duyệt trực tiếp phải bị chặn"},
                )
                assert blocked.status_code == 409, blocked.text

                with SessionTesting() as db:
                    partner = db.get(User, user_id)
                    assert partner is not None
                    partner.phone_verified_at = utcnow()
                    for doc_type in doc_types:
                        db.add(
                            VerificationDocument(
                                user_id=user_id,
                                doc_type=doc_type,
                                file_path=f"/static/kyc/e2e-{doc_type.lower()}.png",
                                mime_type="image/png",
                                size_bytes=128,
                                digest=f"e2e-{user_id}-{doc_type}",
                                review_status="PENDING",
                            )
                        )
                    db.commit()

                approved = client.post(
                    f"/api/v1/admin/verifications/{user_id}/approve",
                    headers=admin_headers,
                    json={"note": "Duyệt hồ sơ KYC E2E"},
                )
                assert approved.status_code == 200, approved.text

            approve_partner_with_kyc(
                m_reg.json()["user"]["id"],
                ("BUSINESS_LICENSE", "FOOD_SAFETY_CERT", "STORE_PHOTO"),
            )
            m_token = client.post(
                "/api/v1/auth/login",
                json={"username": "merchant_e2e@labep.vn", "password": "Password123!"},
            ).json()["access_token"]
            rest_id = client.get(
                "/api/v1/merchant/profile",
                headers={"Authorization": f"Bearer {m_token}"},
            ).json()["profile"]["restaurant_id"]

            assert (
                client.put(
                    "/api/v1/merchant/profile",
                    headers={"Authorization": f"Bearer {m_token}"},
                    json={"is_open": True},
                ).status_code
                == 200
            )

            # Cập nhật geom WKT để SQLite ST_DistanceSphere mô phỏng PostGIS
            with SessionTesting() as db:
                r = db.get(Restaurant, rest_id)
                r.geom = f"POINT({float(r.longitude)} {float(r.latitude)})"
                db.commit()

            dish = client.post(
                "/api/v1/merchant/dishes",
                headers={"Authorization": f"Bearer {m_token}"},
                json={
                    "name": "Cơm Gà E2E",
                    "category": "Thực đơn chính",
                    "price": 55000,
                },
            ).json()["dish"]

            # 2. Driver đăng ký, nạp ví ký quỹ COD & mở WebSocket Restaurant đồng thời
            d_reg = client.post(
                "/api/v1/auth/register",
                json={
                    "username": "Tài Xế E2E",
                    "email": "driver_e2e@labep.vn",
                    "password": "Password123!",
                    "phone": "0902229999",
                    "role": "driver",
                    "license_plate": "59E2-99999",
                },
            )
            assert d_reg.status_code == 201
            approve_partner_with_kyc(
                d_reg.json()["user"]["id"],
                ("CCCD_FRONT", "CCCD_BACK", "DRIVER_LICENSE"),
            )
            d_token = client.post(
                "/api/v1/auth/login",
                json={"username": "driver_e2e@labep.vn", "password": "Password123!"},
            ).json()["access_token"]
            d_user_id = d_reg.json()["user"]["id"]
            with SessionTesting() as db:
                w = (
                    db.query(
                        __import__("app.model.entities", fromlist=["Wallet"]).Wallet
                    )
                    .filter_by(user_id=d_user_id)
                    .one()
                )
                w.balance = 500000
                db.commit()

            # 3. Customer đăng ký & đặt đơn -> Kiểm tra WebSocket Merchant nhận NEW_ORDER tức thì
            c_reg = client.post(
                "/api/v1/auth/register",
                json={
                    "username": "Khách E2E",
                    "email": "cust_e2e@labep.vn",
                    "password": "Password123!",
                    "phone": "0903339999",
                    "role": "customer",
                },
            )
            assert c_reg.status_code == 201
            c_token = c_reg.json()["access_token"]

            with client.websocket_connect("/ws/restaurant/orders") as rest_ws:
                rest_ws.send_json({"token": m_token})
                assert rest_ws.receive_json()["event"] == "CONNECTED"
                assert (
                    client.post(
                        "/api/v1/customer/cart/items",
                        headers={"Authorization": f"Bearer {c_token}"},
                        json={"dish_id": dish["id"], "quantity": 2},
                    ).status_code
                    == 201
                )
                order = client.post(
                    "/api/v1/customer/orders",
                    headers={"Authorization": f"Bearer {c_token}"},
                    json={
                        "delivery_address": {
                            "address": "45 Lê Thánh Tôn, Q1",
                            "latitude": 10.7778,
                            "longitude": 106.7012,
                        },
                        "payment_method": "COD",
                    },
                ).json()
                ws_msg = rest_ws.receive_json()
                assert (
                    ws_msg["event"] == "NEW_ORDER" and ws_msg["order_id"] == order["id"]
                )

            # 4. Merchant nhận đơn & hoàn tất chế biến READY_FOR_PICKUP
            assert (
                client.patch(
                    f"/api/v1/merchant/orders/{order['id']}/status",
                    headers={"Authorization": f"Bearer {m_token}"},
                    json={"status": "ACCEPTED"},
                ).status_code
                == 200
            )
            assert (
                client.post(
                    f"/api/v1/merchant/orders/{order['id']}/ready",
                    headers={"Authorization": f"Bearer {m_token}"},
                ).status_code
                == 200
            )

            # 5. Driver bật online, cập nhật GPS, nhận offer & giao hàng hoàn tất
            with SessionTesting() as db:
                drv = db.query(Driver).filter_by(user_id=d_user_id).one()
                drv.geom = "POINT(106.691405 10.778921)"
                db.commit()

            assert (
                client.patch(
                    "/api/v1/driver/status",
                    headers={"Authorization": f"Bearer {d_token}"},
                    json={"is_online": True},
                ).status_code
                == 200
            )
            loc_resp = client.post(
                "/api/v1/driver/location",
                headers={"Authorization": f"Bearer {d_token}"},
                json={"latitude": 10.778921, "longitude": 106.691405},
            )
            assert loc_resp.status_code == 200
            assert any(o["order_id"] == order["id"] for o in loc_resp.json()["offers"])

            assert (
                client.post(
                    f"/api/v1/driver/orders/{order['id']}/response",
                    headers={"Authorization": f"Bearer {d_token}"},
                    json={"action": "ACCEPT"},
                ).status_code
                == 200
            )
            assert (
                client.patch(
                    f"/api/v1/driver/orders/{order['id']}/step",
                    headers={"Authorization": f"Bearer {d_token}"},
                    json={"step": "ARRIVED_AT_STORE"},
                ).status_code
                == 200
            )
            assert (
                client.patch(
                    f"/api/v1/driver/orders/{order['id']}/step",
                    headers={"Authorization": f"Bearer {d_token}"},
                    json={"step": "PICKED_UP"},
                ).status_code
                == 200
            )
            completed = client.post(
                f"/api/v1/driver/orders/{order['id']}/complete",
                headers={"Authorization": f"Bearer {d_token}"},
                json={"cod_collected": True},
            )
            assert (
                completed.status_code == 200
                and completed.json()["trip"]["status"] == "DELIVERED"
            )

            # 6. Admin kiểm tra báo cáo tổng quan, bản đồ điều phối & audit logs
            overview = client.get(
                "/api/v1/admin/reports/overview",
                headers=admin_headers,
            ).json()
            assert overview["completed_orders"] == 1 and overview["gmv"] == 110000
            logs = client.get(
                "/api/v1/admin/audit-logs",
                headers=admin_headers,
            ).json()
            assert logs["total"] >= 4
            map_data = client.get(
                "/api/v1/admin/dispatch/map",
                headers=admin_headers,
            ).json()
            assert len(map_data["drivers"]) == 1
    finally:
        app.dependency_overrides.clear()
        for col, col_type, comp in saved_cols:
            col.type = col_type
            col.computed = comp
        sqlite_engine.dispose()


def test_load_benchmark_500_concurrent_websockets_and_http():
    """Kiểm thử tải hệ thống (STT 42 & 45): mô phỏng 500 kết nối WebSocket & 500 HTTP requests."""
    report = run_load_benchmark(ws_connections=500, http_requests=500, concurrency=50)
    assert report["websocket"]["succeeded"] == 500, report["websocket"].get(
        "sample_errors"
    )
    assert report["websocket"]["failed"] == 0, report["websocket"]
    assert report["http"]["succeeded"] == 500, report["http"].get("sample_errors")
    assert report["http"]["failed"] == 0, report["http"]
