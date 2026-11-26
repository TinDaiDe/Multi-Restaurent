"""Tests for Auth & Common APIs (STT 17–21), Merchant APIs (STT 22–32), and full 48-API coverage."""

from decimal import Decimal
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import select

from app.model.entities import (
    FoodItem,
    Order,
    OrderStatus,
    PaymentStatus,
    Restaurant,
    User,
    Wallet,
)
from app.services import auth, proofs
from app.services.auth import issue_token
from mainsever import app

AUTH = "/api/v1/auth"
COMMON = "/api/v1/common"
MERCHANT = "/api/v1/merchant"
CUSTOMER = "/api/v1/customer"
DRIVER = "/api/v1/driver"
ADMIN = "/api/v1/admin"


def sample_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (8, 8), "orange").save(buf, format="PNG")
    return buf.getvalue()


def as_user(client, user_id: int):
    client.headers["Authorization"] = "Bearer " + issue_token(user_id)


# ==============================================================================
# 1. UNIT & CONTRACT TESTS (Chạy độc lập không cần kết nối PostgreSQL)
# ==============================================================================
def test_all_48_excel_api_routes_registered_in_fastapi():
    """Kiểm tra toàn bộ 48 API trong sheet 'Danh sách các API' đều đã được đăng ký."""
    http_routes: set[tuple[str, str]] = set()
    ws_routes: set[str] = set()
    openapi_paths = app.openapi().get("paths", {})
    for path, methods_dict in openapi_paths.items():
        for m in methods_dict.keys():
            http_routes.add((m.upper(), path))
    for route in list(getattr(app, "routes", [])) + list(
        getattr(app.router, "routes", [])
    ):
        path = getattr(route, "path", "") or getattr(route, "path_format", "")
        methods = getattr(route, "methods", None)
        if methods:
            for m in methods:
                http_routes.add((m.upper(), path))
        elif path:
            ws_routes.add(path)
    import Routers.CustomerAPI as cust_api

    for route in getattr(cust_api.router, "routes", []):
        path = getattr(route, "path", "") or getattr(route, "path_format", "")
        if not getattr(route, "methods", None) and path:
            ws_routes.add(path)

    expected_http = [
        # 1–16: Customer
        ("GET", "/api/v1/customer/dishes/recommended"),
        ("GET", "/api/v1/customer/restaurants/featured"),
        ("GET", "/api/v1/customer/restaurants/{restaurant_id}/menu"),
        ("GET", "/api/v1/customer/dishes/{dish_id}"),
        ("GET", "/api/v1/customer/cart"),
        ("POST", "/api/v1/customer/cart/items"),
        ("PUT", "/api/v1/customer/cart/items/{item_id}"),
        ("DELETE", "/api/v1/customer/cart/items/{item_id}"),
        ("DELETE", "/api/v1/customer/cart"),
        ("POST", "/api/v1/customer/orders"),
        ("GET", "/api/v1/customer/orders/{order_id}/tracking"),
        ("GET", "/api/v1/customer/orders"),
        ("GET", "/api/v1/customer/orders/{order_id}"),
        ("GET", "/api/v1/customer/profile"),
        ("PUT", "/api/v1/customer/profile"),
        # 17–21: Auth & Common
        ("POST", "/api/v1/auth/register"),
        ("POST", "/api/v1/auth/login"),
        ("POST", "/api/v1/auth/logout"),
        ("POST", "/api/v1/auth/refresh"),
        ("POST", "/api/v1/common/upload"),
        # 22–32: Merchant
        ("GET", "/api/v1/merchant/orders"),
        ("PATCH", "/api/v1/merchant/orders/{order_id}/status"),
        ("POST", "/api/v1/merchant/orders/{order_id}/ready"),
        ("GET", "/api/v1/merchant/categories"),
        ("POST", "/api/v1/merchant/categories"),
        ("GET", "/api/v1/merchant/dishes"),
        ("POST", "/api/v1/merchant/dishes"),
        ("PUT", "/api/v1/merchant/dishes/{dish_id}"),
        ("PATCH", "/api/v1/merchant/dishes/{dish_id}/availability"),
        ("DELETE", "/api/v1/merchant/dishes/{dish_id}"),
        ("GET", "/api/v1/merchant/profile"),
        ("PUT", "/api/v1/merchant/profile"),
        ("GET", "/api/v1/merchant/analytics/revenue"),
        # 33–39: Driver
        ("PATCH", "/api/v1/driver/status"),
        ("POST", "/api/v1/driver/location"),
        ("POST", "/api/v1/driver/orders/{order_id}/response"),
        ("GET", "/api/v1/driver/orders/current"),
        ("PATCH", "/api/v1/driver/orders/{order_id}/step"),
        ("POST", "/api/v1/driver/orders/{order_id}/complete"),
        ("GET", "/api/v1/driver/earnings"),
        # 40–48: Admin
        ("GET", "/api/v1/admin/users"),
        ("PATCH", "/api/v1/admin/users/{user_id}/status"),
        ("GET", "/api/v1/admin/orders/incidents"),
        ("POST", "/api/v1/admin/orders/{order_id}/cancel"),
        ("GET", "/api/v1/admin/audit-logs"),
        ("GET", "/api/v1/admin/dispatch/map"),
        ("GET", "/api/v1/admin/reports/overview"),
        ("GET", "/api/v1/admin/settings/fees"),
        ("PUT", "/api/v1/admin/settings/fees"),
    ]
    for method, path in expected_http:
        assert (method, path) in http_routes, f"Thiếu route {method} {path}"
    assert "/ws/orders/{order_id}/tracking" in ws_routes


def test_password_hashing_and_token_revocation_unit(monkeypatch, tmp_path):
    monkeypatch.setenv(
        "AUTH_SECRET", "unit-test-secret-key-at-least-32-characters-long"
    )
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))

    hashed = auth.hash_password("MatKhauAnToan123")
    assert auth.verify_password("MatKhauAnToan123", hashed)
    assert not auth.verify_password("SaiMatKhau", hashed)
    assert auth.verify_password("12345678", auth.SEED_BCRYPT_HASH)

    pair = auth.issue_token_pair(10)
    assert auth.token_user_id(pair["access_token"]) == 10
    refresh_decoded = auth.decode_signed_token(
        pair["refresh_token"], allowed_purposes={"refresh-token-v1"}
    )
    assert refresh_decoded["sub"] == 10

    auth.revoke_token(None, pair["access_token"])
    with pytest.raises(Exception):
        auth.token_user_id(pair["access_token"])

    fname, size = proofs.save_upload(sample_png_bytes())
    assert size > 0 and proofs.upload_path(fname).is_file()


def test_auth_and_merchant_http_endpoints_end_to_end_sqlite(monkeypatch, tmp_path):
    """Kiểm thử thực tế toàn bộ HTTP endpoints Auth (17–21) & Merchant (22–32) qua TestClient."""
    from sqlalchemy import BigInteger, String, create_engine
    from sqlalchemy.dialects.postgresql import JSONB
    from sqlalchemy.ext.compiler import compiles
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.model.customer import CartItem, Voucher  # noqa: F401
    from app.model.database import Base, get_db
    from app.model.entities import Driver
    from app.model.operations import (
        AuditLog,
        DriverOffer,
        FeeSettings,
        RevokedToken,
        UploadedFile,
    )  # noqa: F401

    @compiles(JSONB, "sqlite")
    def _compile_jsonb_sqlite(_element, _compiler, **_kw):
        return "JSON"

    @compiles(BigInteger, "sqlite")
    def _compile_bigint_sqlite(_element, _compiler, **_kw):
        return "INTEGER"

    monkeypatch.setenv("AUTH_SECRET", "sqlite-e2e-test-secret-key-minimum-32-chars")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))

    # Tạm thay Geometry(Computed) bằng String cho SQLite in-memory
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
        with SessionTesting() as init_db:
            init_db.add(FeeSettings(id=1))
            init_db.commit()

        def override_get_db():
            with SessionTesting() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        with TestClient(app) as c:
            # 1. STT 17: Register Merchant
            r_reg = c.post(
                AUTH + "/register",
                json={
                    "username": "Chủ Quán Test",
                    "email": "merchant_test@labep.vn",
                    "password": "Password123!",
                    "phone": "0901112222",
                    "role": "merchant",
                    "restaurant_name": "Bếp Nhà Test",
                    "restaurant_address": "19 Nguyễn Hữu Thọ, Quận 7",
                    "latitude": 10.7326,
                    "longitude": 106.6998,
                },
            )
            assert r_reg.status_code == 201, r_reg.text

            assert r_reg.json()["user"]["status"] == "PENDING_APPROVAL"
            with SessionTesting() as db:
                from app.model.entities import UserStatus

                user = db.get(User, r_reg.json()["user"]["id"])
                user.status, user.is_verified = UserStatus.ACTIVE, True
                user.restaurant.is_active = user.restaurant.is_open = True
                db.commit()

            # 2. STT 18: Login (Form-urlencoded & JSON)
            r_login = c.post(
                AUTH + "/login",
                data={"username": "merchant_test@labep.vn", "password": "Password123!"},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            assert r_login.status_code == 200, r_login.text
            access_token = r_login.json()["access_token"]
            refresh_token = r_login.json()["refresh_token"]

            # 3. STT 20: Refresh token
            r_refresh = c.post(AUTH + "/refresh", json={"refresh_token": refresh_token})
            assert r_refresh.status_code == 200, r_refresh.text
            access_token = r_refresh.json()["access_token"]
            c.headers["Authorization"] = f"Bearer {access_token}"

            # 4. STT 21: Common upload
            r_up = c.post(
                COMMON + "/upload",
                data={"category": "dish"},
                files={"file": ("dish.png", sample_png_bytes(), "image/png")},
            )
            assert r_up.status_code == 201, r_up.text
            uploaded_url = r_up.json()["url"]
            assert c.get(uploaded_url).status_code == 200

            # 5. STT 25: Merchant Categories GET/POST
            r_cat = c.post(MERCHANT + "/categories", json={"name": "Món Nước Đặc Biệt"})
            assert r_cat.status_code == 201, r_cat.text
            assert c.get(MERCHANT + "/categories").json()["total"] == 2

            # 6. STT 26–30: Merchant Dishes CRUD + Availability
            r_dish = c.post(
                MERCHANT + "/dishes",
                json={
                    "name": "Phở Bò Wagyu",
                    "category": "Món Nước Đặc Biệt",
                    "price": 95000,
                    "image_url": uploaded_url,
                    "toppings": [{"name": "Thêm bò viên", "price": 15000}],
                },
            )
            assert r_dish.status_code == 201, r_dish.text
            dish_id = r_dish.json()["dish"]["id"]
            assert c.get(MERCHANT + "/dishes").json()["total"] == 1
            assert (
                c.put(MERCHANT + f"/dishes/{dish_id}", json={"price": 99000}).json()[
                    "dish"
                ]["price"]
                == 99000
            )
            assert (
                c.patch(
                    MERCHANT + f"/dishes/{dish_id}/availability",
                    json={"is_available": False},
                ).json()["is_available"]
                is False
            )
            assert (
                c.patch(
                    MERCHANT + f"/dishes/{dish_id}/availability",
                    json={"is_available": True},
                ).json()["is_available"]
                is True
            )

            # 7. STT 31: Merchant Profile GET/PUT
            assert c.get(MERCHANT + "/profile").status_code == 200
            r_prof = c.put(
                MERCHANT + "/profile",
                json={
                    "name": "Bếp Nhà Test Flagship",
                    "open_time": "06:00",
                    "close_time": "22:00",
                },
            )
            assert (
                r_prof.status_code == 200
                and r_prof.json()["profile"]["name"] == "Bếp Nhà Test Flagship"
            )

            # 8. STT 17: Register Customer & Place Order -> STT 22–24 Merchant Order Handling -> STT 32 Revenue
            r_cust = c.post(
                AUTH + "/register",
                json={
                    "username": "Khách Đặt Món",
                    "email": "cust_order@labep.vn",
                    "password": "Password123!",
                    "phone": "0903334444",
                    "role": "customer",
                },
            )
            assert r_cust.status_code == 201
            cust_token = r_cust.json()["access_token"]
            c.headers["Authorization"] = f"Bearer {cust_token}"

            assert (
                c.post(
                    CUSTOMER + "/cart/items",
                    json={
                        "dish_id": dish_id,
                        "quantity": 2,
                        "selected_toppings": [
                            {"group": "Topping thêm", "option": "Thêm bò viên"}
                        ],
                    },
                ).status_code
                == 201
            )
            r_order = c.post(
                CUSTOMER + "/orders",
                json={
                    "delivery_address": {
                        "address": "25 Nguyễn Hữu Thọ, Quận 7",
                        "latitude": 10.7330,
                        "longitude": 106.7000,
                    },
                    "payment_method": "COD",
                },
            )
            assert r_order.status_code == 201, r_order.text
            order_id = r_order.json()["id"]

            # Switch back to Merchant
            c.headers["Authorization"] = f"Bearer {access_token}"
            orders_list = c.get(MERCHANT + "/orders").json()
            assert (
                orders_list["total"] == 1 and orders_list["orders"][0]["id"] == order_id
            )

            assert (
                c.patch(
                    MERCHANT + f"/orders/{order_id}/status", json={"status": "ACCEPTED"}
                ).status_code
                == 200
            )
            assert c.post(MERCHANT + f"/orders/{order_id}/ready").status_code == 200
            assert c.get(MERCHANT + "/analytics/revenue").status_code == 200
            assert c.delete(MERCHANT + f"/dishes/{dish_id}").status_code == 200

            # 9. STT 19: Logout revokes token
            assert c.post(AUTH + "/logout").status_code == 200
            assert c.get(MERCHANT + "/profile").status_code == 401
    finally:
        app.dependency_overrides.clear()
        for col, col_type, comp in saved_cols:
            col.type = col_type
            col.computed = comp
        sqlite_engine.dispose()


# ==============================================================================
# 2. POSTGRESQL INTEGRATION TESTS (Chạy khi cấu hình TEST_DATABASE_URL)
# ==============================================================================
def test_auth_register_login_refresh_logout_and_common_upload(client):
    client.headers.pop("Authorization", None)
    reg = client.post(
        AUTH + "/register",
        json={
            "username": "Khách Hàng Mới",
            "email": "newcustomer@labep.vn",
            "password": "Password123!",
            "phone": "0912345678",
            "role": "customer",
        },
    )
    assert reg.status_code == 201, reg.text
    data = reg.json()
    assert data["access_token"] and data["refresh_token"]
    assert data["user"]["role"] == "CUSTOMER"

    # Duplicate email/phone rejected
    assert (
        client.post(
            AUTH + "/register",
            json={
                "username": "Trùng",
                "email": "newcustomer@labep.vn",
                "password": "Password123!",
                "phone": "0912345679",
                "role": "customer",
            },
        ).status_code
        == 409
    )

    # Login with form data (OAuth2 style) and with seeded account
    form_login = client.post(
        AUTH + "/login",
        data={"username": "khachhang@labep.vn", "password": "12345678"},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert form_login.status_code == 200, form_login.text
    access_tok = form_login.json()["access_token"]
    refresh_tok = form_login.json()["refresh_token"]

    # Refresh token rotation
    refreshed = client.post(AUTH + "/refresh", json={"refresh_token": refresh_tok})
    assert refreshed.status_code == 200, refreshed.text
    new_access = refreshed.json()["access_token"]
    # Old refresh token cannot be reused
    assert (
        client.post(AUTH + "/refresh", json={"refresh_token": refresh_tok}).status_code
        == 401
    )

    # Common upload using new_access
    client.headers["Authorization"] = f"Bearer {new_access}"
    up = client.post(
        COMMON + "/upload",
        data={"category": "avatar"},
        files={"file": ("avatar.png", sample_png_bytes(), "image/png")},
    )
    assert up.status_code == 201, up.text
    file_url = up.json()["url"]
    assert client.get(file_url).status_code == 200
    assert (
        client.put(CUSTOMER + "/profile", json={"avatar_url": file_url}).status_code
        == 200
    )

    # Logout invalidates access token
    assert client.post(AUTH + "/logout").status_code == 200
    assert client.get(CUSTOMER + "/profile").status_code == 401


def test_merchant_crud_and_full_order_lifecycle_with_db(client):
    # 1. Merchant manages categories & dishes in PostgreSQL
    as_user(client, 2)  # Chủ quán Bếp Nhà
    cat_resp = client.post(
        MERCHANT + "/categories",
        json={"name": "Món Tráng Miệng Mới", "description": "Chè & Bánh"},
    )
    assert cat_resp.status_code == 201, cat_resp.text
    cats = client.get(MERCHANT + "/categories").json()
    assert any(c["name"] == "Món Tráng Miệng Mới" for c in cats["categories"])

    dish_resp = client.post(
        MERCHANT + "/dishes",
        json={
            "name": "Bánh Flan Caramel",
            "category": "Món Tráng Miệng Mới",
            "price": 25000,
            "toppings": [{"name": "Thêm trân châu", "price": 5000}],
            "is_available": True,
        },
    )
    assert dish_resp.status_code == 201, dish_resp.text
    dish_id = dish_resp.json()["dish"]["id"]

    # Update dish & toggle availability
    assert (
        client.put(MERCHANT + f"/dishes/{dish_id}", json={"price": 28000}).status_code
        == 200
    )
    assert (
        client.patch(
            MERCHANT + f"/dishes/{dish_id}/availability", json={"is_available": False}
        ).status_code
        == 200
    )

    # Customer immediately sees dish unavailable in DB
    as_user(client, 4)
    assert (
        client.post(
            CUSTOMER + "/cart/items", json={"dish_id": dish_id, "quantity": 1}
        ).status_code
        == 409
    )

    # Merchant re-enables dish
    as_user(client, 2)
    assert (
        client.patch(
            MERCHANT + f"/dishes/{dish_id}/availability", json={"is_available": True}
        ).status_code
        == 200
    )

    # 2. Customer adds dish to cart and checks out with WALLET payment
    as_user(client, 4)
    assert (
        client.post(
            CUSTOMER + "/cart/items",
            json={
                "dish_id": dish_id,
                "quantity": 2,
                "selected_toppings": [
                    {"group": "Topping thêm", "option": "Thêm trân châu"}
                ],
            },
        ).status_code
        == 201
    )
    order_resp = client.post(
        CUSTOMER + "/orders",
        json={
            "delivery_address": {
                "address": "124 Nguyễn Thị Minh Khai, Quận 3",
                "latitude": 10.778921,
                "longitude": 106.691405,
            },
            "payment_method": "WALLET",
            "payment_token": "WALLET_CONFIRM",
        },
    )
    assert order_resp.status_code == 201, order_resp.text
    order_id = order_resp.json()["id"]
    assert order_resp.json()["payment_status"] == "PAID"

    # 3. Merchant views live orders, accepts, and marks ready
    as_user(client, 2)
    live = client.get(MERCHANT + "/orders?status=PENDING_CONFIRMATION").json()
    assert order_id in [o["id"] for o in live["orders"]]
    assert (
        client.patch(
            MERCHANT + f"/orders/{order_id}/status", json={"status": "ACCEPTED"}
        ).status_code
        == 200
    )
    assert client.post(MERCHANT + f"/orders/{order_id}/ready").status_code == 200
    with client.db_factory() as db:
        assert db.get(Order, order_id).status == OrderStatus.READY_FOR_PICKUP

    # 4. Merchant profile update & revenue analytics
    prof = client.put(
        MERCHANT + "/profile", json={"prep_time_minutes": 12, "open_time": "06:30"}
    ).json()
    assert (
        prof["profile"]["prep_time_minutes"] == 12
        and prof["profile"]["open_time"] == "06:30"
    )
    rev = client.get(MERCHANT + "/analytics/revenue").json()
    assert rev["ok"] is True and rev["orders_count"] >= 1

    # 5. Soft-delete dish preserves historical OrderItem
    assert client.delete(MERCHANT + f"/dishes/{dish_id}").status_code == 200
    with client.db_factory() as db:
        assert db.get(FoodItem, dish_id).is_active is False


def test_merchant_reject_prepaid_order_refunds_customer_wallet(client):
    as_user(client, 4)
    with client.db_factory() as db:
        before_wallet = db.scalar(select(Wallet).where(Wallet.user_id == 4)).balance
    assert (
        client.post(
            CUSTOMER + "/cart/items",
            json={
                "dish_id": 1,
                "quantity": 1,
                "selected_toppings": [{"group": "Khẩu phần", "option": "Vừa"}],
            },
        ).status_code
        == 201
    )
    created = client.post(
        CUSTOMER + "/orders",
        json={
            "delivery_address": {
                "address": "124 Nguyễn Thị Minh Khai, Quận 3",
                "latitude": 10.778921,
                "longitude": 106.691405,
            },
            "payment_method": "WALLET",
            "payment_token": "WALLET_CONFIRM",
        },
    )
    assert created.status_code == 201, created.text
    order_id = created.json()["id"]

    as_user(client, 2)
    rejected = client.patch(
        MERCHANT + f"/orders/{order_id}/status",
        json={"status": "REJECTED", "reason": "Quán vừa hết nguyên liệu"},
    )
    assert rejected.status_code == 200, rejected.text
    with client.db_factory() as db:
        order = db.get(Order, order_id)
        assert order.status == OrderStatus.REJECTED
        assert order.payment_status == PaymentStatus.REFUNDED
        after_wallet = db.scalar(select(Wallet).where(Wallet.user_id == 4)).balance
        assert after_wallet == before_wallet
