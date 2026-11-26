"""Tests for completed platform features: login lockout, wallet topup/withdraw, sandbox checkout,
order reviews & ratings, voucher CRUD, 300s auto-expire pending orders, and unified auth UI markers.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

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


@contextmanager
def complete_test_harness(monkeypatch, tmp_path):
    @compiles(JSONB, "sqlite")
    def _compile_jsonb_sqlite(_element, _compiler, **_kw):
        return "JSON"

    @compiles(BigInteger, "sqlite")
    def _compile_bigint_sqlite(_element, _compiler, **_kw):
        return "INTEGER"

    monkeypatch.setenv("AUTH_SECRET", "complete-platform-features-secret-min-32-chars")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("ENABLE_SANDBOX_WALLET", "true")
    monkeypatch.setenv("ENABLE_SANDBOX_PAYMENTS", "true")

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
            db.add_all(
                [
                    SystemConfig(
                        key="MAX_LOGIN_ATTEMPTS",
                        value="5",
                        unit="lần",
                        description="Max failed logins",
                    ),
                    SystemConfig(
                        key="LOGIN_LOCKOUT_MINUTES",
                        value="15",
                        unit="phút",
                        description="Lockout minutes",
                    ),
                    SystemConfig(
                        key="RESTAURANT_ACCEPT_TIMEOUT_SEC",
                        value="300",
                        unit="giây",
                        description="Auto expire",
                    ),
                ]
            )
            db.commit()

        def override_get_db():
            with SessionTesting() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        with TestClient(app) as client:
            yield client, SessionTesting
    finally:
        app.dependency_overrides.clear()
        for col, col_type, comp in saved_cols:
            col.type = col_type
            col.computed = comp
        sqlite_engine.dispose()


def _seed_base(db):
    pwd = hash_password("Pass1234!")
    admin = User(
        full_name="Admin User",
        email="admin_comp@labep.vn",
        phone="0911000001",
        password_hash=pwd,
        role=UserRole.ADMIN,
        status=UserStatus.ACTIVE,
    )
    merchant = User(
        full_name="Merchant User",
        email="merchant_comp@labep.vn",
        phone="0911000002",
        password_hash=pwd,
        role=UserRole.RESTAURANT_MANAGER,
        status=UserStatus.ACTIVE,
    )
    cust1 = User(
        full_name="Customer One",
        email="cust1_comp@labep.vn",
        phone="0911000003",
        password_hash=pwd,
        role=UserRole.CUSTOMER,
        status=UserStatus.ACTIVE,
        delivery_addresses=[
            {
                "id": "addr1",
                "label": "Nhà",
                "address": "19 Nguyễn Hữu Thọ, Quận 7",
                "latitude": 10.7350,
                "longitude": 106.7010,
                "is_default": True,
            }
        ],
    )
    cust2 = User(
        full_name="Customer Two",
        email="cust2_comp@labep.vn",
        phone="0911000004",
        password_hash=pwd,
        role=UserRole.CUSTOMER,
        status=UserStatus.ACTIVE,
    )
    drv_user = User(
        full_name="Driver One",
        email="drv1_comp@labep.vn",
        phone="0911000005",
        password_hash=pwd,
        role=UserRole.DRIVER,
        status=UserStatus.ACTIVE,
    )
    db.add_all([admin, merchant, cust1, cust2, drv_user])
    db.flush()

    rest = Restaurant(
        owner_id=merchant.id,
        name="Bếp Lá Đánh Giá",
        slug="bep-la-danh-gia",
        phone="0911000099",
        address="19 Nguyễn Hữu Thọ, Quận 7",
        latitude=Decimal("10.7326000"),
        longitude=Decimal("106.6998000"),
        max_delivery_radius_km=Decimal("8.00"),
        rating_avg=Decimal("0.00"),
        rating_count=0,
        is_active=True,
        is_open=True,
    )
    db.add(rest)
    db.flush()

    menu = Menu(restaurant_id=rest.id, name="Chính", display_order=1, is_active=True)
    db.add(menu)
    db.flush()

    dish = FoodItem(
        restaurant_id=rest.id,
        menu_id=menu.id,
        name="Cơm Tấm Sườn",
        base_price=Decimal("85000.00"),
        is_available=True,
        is_active=True,
    )
    db.add(dish)

    driver = Driver(
        user_id=drv_user.id,
        vehicle_type=VehicleType.MOTORBIKE,
        license_plate="59D1-55555",
        is_online=True,
        is_busy=False,
        rating_avg=Decimal("0.00"),
        rating_count=0,
    )
    db.add(driver)
    db.commit()
    return {
        "admin": admin,
        "merchant": merchant,
        "cust1": cust1,
        "cust2": cust2,
        "drv_user": drv_user,
        "driver": driver,
        "rest": rest,
        "dish": dish,
    }


def _hdr(uid: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(uid)}"}


def test_login_lockout_max_attempts_and_reset(monkeypatch, tmp_path):
    with complete_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            _seed_base(db)

        for attempt_idx in range(4):
            r = client.post(
                "/api/v1/auth/login",
                json={
                    "username": "cust1_comp@labep.vn",
                    "password": f"Wrong{attempt_idx}",
                },
            )
            assert r.status_code == 401, r.text

        # 5th failed attempt triggers 429 lockout
        r5 = client.post(
            "/api/v1/auth/login",
            json={"username": "cust1_comp@labep.vn", "password": "Wrong4"},
        )
        assert r5.status_code == 429, r5.text

        # Even correct password is blocked while locked out
        r_locked = client.post(
            "/api/v1/auth/login",
            json={"username": "cust1_comp@labep.vn", "password": "Pass1234!"},
        )
        assert r_locked.status_code == 429

        # Second account: 3 failed logins then valid login resets LoginAttempt counter
        for i in range(3):
            assert (
                client.post(
                    "/api/v1/auth/login",
                    json={"username": "cust2_comp@labep.vn", "password": f"Bad{i}"},
                ).status_code
                == 401
            )
        r_ok = client.post(
            "/api/v1/auth/login",
            json={"username": "cust2_comp@labep.vn", "password": "Pass1234!"},
        )
        assert r_ok.status_code == 200, r_ok.text
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"username": "cust2_comp@labep.vn", "password": "BadReset"},
            ).status_code
            == 401
        )


def test_wallet_me_topup_withdraw_and_cod_locked_balance(monkeypatch, tmp_path):
    with complete_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_base(db)
            drv_uid = actors["drv_user"].id
            db.add(
                Wallet(
                    user_id=drv_uid,
                    owner_type=WalletOwner.DRIVER,
                    balance=Decimal("0.00"),
                    locked_balance=Decimal("0.00"),
                    min_required_balance=Decimal("100000.00"),
                    is_locked_for_dispatch=True,
                )
            )
            db.commit()

        hdr = _hdr(drv_uid)
        r0 = client.get("/api/v1/wallet/me", headers=hdr)
        assert r0.status_code == 200
        assert r0.json()["available_balance"] == 0.0

        # Topup 300,000 VND unlocks driver dispatch
        r_top = client.post(
            "/api/v1/wallet/topup",
            headers=hdr,
            json={"amount": 300000, "note": "Nap ky quy COD"},
        )
        assert r_top.status_code == 200, r_top.text
        w_data = r_top.json()["wallet"]
        assert w_data["balance"] == 300000.0
        assert w_data["is_locked_for_dispatch"] is False
        assert len(w_data["transactions"]) == 1

        # Simulate 200,000 locked COD reserve -> only 100,000 available
        with SessionTesting() as db:
            w = db.scalar(select(Wallet).where(Wallet.user_id == drv_uid))
            w.locked_balance = Decimal("200000.00")
            db.commit()

        assert (
            client.post(
                "/api/v1/wallet/withdraw", headers=hdr, json={"amount": 150000}
            ).status_code
            == 409
        )
        r_wd = client.post(
            "/api/v1/wallet/withdraw", headers=hdr, json={"amount": 100000}
        )
        assert r_wd.status_code == 200, r_wd.text
        assert r_wd.json()["wallet"]["balance"] == 200000.0
        assert r_wd.json()["wallet"]["available_balance"] == 0.0


def test_sandbox_payment_token_and_checkout_compatibility(monkeypatch, tmp_path):
    with complete_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_base(db)
            cust_id = actors["cust1"].id
            dish_id = actors["dish"].id

        hdr = _hdr(cust_id)
        assert (
            client.post(
                "/api/v1/customer/cart/items",
                headers=hdr,
                json={"dish_id": dish_id, "quantity": 1},
            ).status_code
            == 201
        )

        # Wallet checkout authenticates and checks its actual balance; no fake gateway token needed.
        r_501 = client.post(
            "/api/v1/customer/orders",
            headers=hdr,
            json={
                "delivery_address": "19 Nguyễn Hữu Thọ, Quận 7",
                "payment_method": "WALLET",
            },
        )
        assert r_501.status_code == 409

        # WALLET uses its balance directly and cannot create gateway intents.
        r_insuff = client.post(
            "/api/v1/payments/sandbox/token",
            headers=hdr,
            json={"payment_method": "WALLET", "amount": 100000},
        )
        assert r_insuff.status_code == 422

        # Customer tops up wallet then checks out without a gateway token.
        assert (
            client.post(
                "/api/v1/wallet/topup", headers=hdr, json={"amount": 500000}
            ).status_code
            == 200
        )
        r_tok = client.post(
            "/api/v1/payments/sandbox/token",
            headers=hdr,
            json={"payment_method": "WALLET", "amount": 100000},
        )
        assert r_tok.status_code == 422, r_tok.text

        r_order = client.post(
            "/api/v1/customer/orders",
            headers=hdr,
            json={
                "delivery_address": "19 Nguyễn Hữu Thọ, Quận 7",
                "payment_method": "WALLET",
            },
        )
        assert r_order.status_code == 201, r_order.text
        order = r_order.json()
        assert order["payment_status"] == "PAID"

        w_after = client.get("/api/v1/wallet/me", headers=hdr).json()
        assert w_after["balance"] == 500000.0 - order["total_amount"]


def test_order_review_lifecycle_and_ratings_update(monkeypatch, tmp_path):
    with complete_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_base(db)
            cust1_id = actors["cust1"].id
            cust2_id = actors["cust2"].id
            rest_id = actors["rest"].id
            driver_id = actors["driver"].id
            ord_pending = Order(
                order_code="ORD-REV-PEND",
                customer_id=cust1_id,
                restaurant_id=rest_id,
                status=OrderStatus.PENDING_CONFIRMATION,
                payment_method=PaymentMethod.COD,
                payment_status=PaymentStatus.UNPAID,
                subtotal_amount=Decimal("85000.00"),
                delivery_fee=Decimal("15000.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("100000.00"),
                delivery_address="19 Nguyễn Hữu Thọ",
                delivery_latitude=Decimal("10.7350"),
                delivery_longitude=Decimal("106.7010"),
            )
            ord_done = Order(
                order_code="ORD-REV-DONE",
                customer_id=cust1_id,
                restaurant_id=rest_id,
                driver_id=driver_id,
                status=OrderStatus.COMPLETED,
                payment_method=PaymentMethod.COD,
                payment_status=PaymentStatus.PAID,
                subtotal_amount=Decimal("85000.00"),
                delivery_fee=Decimal("15000.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("100000.00"),
                delivery_address="19 Nguyễn Hữu Thọ",
                delivery_latitude=Decimal("10.7350"),
                delivery_longitude=Decimal("106.7010"),
            )
            db.add_all([ord_pending, ord_done])
            db.commit()
            pend_id, done_id = ord_pending.id, ord_done.id

        hdr1 = _hdr(cust1_id)
        hdr2 = _hdr(cust2_id)
        assert (
            client.post(
                f"/api/v1/customer/orders/{pend_id}/review",
                headers=hdr1,
                json={"restaurant_rating": 5},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/v1/customer/orders/{done_id}/review",
                headers=hdr2,
                json={"restaurant_rating": 5},
            ).status_code
            == 404
        )

        r_rev = client.post(
            f"/api/v1/customer/orders/{done_id}/review",
            headers=hdr1,
            json={
                "restaurant_rating": 5,
                "driver_rating": 4,
                "comment": "Rất ngon, giao nhanh!",
            },
        )
        assert r_rev.status_code == 201, r_rev.text
        body = r_rev.json()
        assert body["restaurant_rating_avg"] == 5.0
        assert body["restaurant_rating_count"] == 1
        assert body["driver_rating_avg"] == 4.0

        # Duplicate review rejected
        assert (
            client.post(
                f"/api/v1/customer/orders/{done_id}/review",
                headers=hdr1,
                json={"restaurant_rating": 3},
            ).status_code
            == 409
        )

        # Public listing + order history flag
        r_pub = client.get(f"/api/v1/customer/restaurants/{rest_id}/reviews")
        assert r_pub.status_code == 200
        assert len(r_pub.json()["items"]) == 1
        assert r_pub.json()["items"][0]["comment"] == "Rất ngon, giao nhanh!"

        hist = client.get("/api/v1/customer/orders", headers=hdr1).json()
        by_id = {it["id"]: it for it in hist["items"]}
        assert by_id[done_id]["reviewed"] is True
        assert by_id[pend_id]["reviewed"] is False


def test_admin_and_customer_vouchers_crud(monkeypatch, tmp_path):
    with complete_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_base(db)
            adm_id = actors["admin"].id

        hdr_adm = _hdr(adm_id)
        r_create = client.post(
            "/api/v1/admin/vouchers",
            headers=hdr_adm,
            json={
                "code": "labep25",
                "discount_type": "PERCENT",
                "amount": 25,
                "min_subtotal": 50000,
                "max_discount": 40000,
                "usage_limit": 50,
            },
        )
        assert r_create.status_code == 201, r_create.text
        assert r_create.json()["code"] == "LABEP25"
        assert (
            client.post(
                "/api/v1/admin/vouchers",
                headers=hdr_adm,
                json={"code": "LABEP25", "discount_type": "FIXED", "amount": 10000},
            ).status_code
            == 409
        )

        assert any(
            v["code"] == "LABEP25"
            for v in client.get("/api/v1/customer/vouchers").json()["items"]
        )

        r_patch = client.patch(
            "/api/v1/admin/vouchers/LABEP25", headers=hdr_adm, json={"is_active": False}
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["is_active"] is False
        assert not any(
            v["code"] == "LABEP25"
            for v in client.get("/api/v1/customer/vouchers").json()["items"]
        )
        assert any(
            v["code"] == "LABEP25"
            for v in client.get("/api/v1/admin/vouchers", headers=hdr_adm).json()[
                "items"
            ]
        )


def test_auto_expire_pending_orders_300s(monkeypatch, tmp_path):
    with complete_test_harness(monkeypatch, tmp_path) as (client, SessionTesting):
        with SessionTesting() as db:
            actors = _seed_base(db)
            adm_id = actors["admin"].id
            cust_id = actors["cust1"].id
            rest_id = actors["rest"].id
            now = utcnow()
            stale = Order(
                order_code="ORD-STALE-300S",
                customer_id=cust_id,
                restaurant_id=rest_id,
                status=OrderStatus.PENDING_CONFIRMATION,
                payment_method=PaymentMethod.VNPAY,
                payment_status=PaymentStatus.PAID,
                subtotal_amount=Decimal("85000.00"),
                delivery_fee=Decimal("15000.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("100000.00"),
                delivery_address="19 Nguyễn Hữu Thọ",
                delivery_latitude=Decimal("10.7350"),
                delivery_longitude=Decimal("106.7010"),
                created_at=now - timedelta(seconds=360),
            )
            fresh = Order(
                order_code="ORD-FRESH-60S",
                customer_id=cust_id,
                restaurant_id=rest_id,
                status=OrderStatus.PENDING_CONFIRMATION,
                payment_method=PaymentMethod.COD,
                payment_status=PaymentStatus.UNPAID,
                subtotal_amount=Decimal("85000.00"),
                delivery_fee=Decimal("15000.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("100000.00"),
                delivery_address="19 Nguyễn Hữu Thọ",
                delivery_latitude=Decimal("10.7350"),
                delivery_longitude=Decimal("106.7010"),
                created_at=now - timedelta(seconds=60),
            )
            db.add_all([stale, fresh])
            db.flush()
            db.add(
                Payment(
                    order_id=stale.id,
                    payer_id=cust_id,
                    transaction_ref="VNP-STALE",
                    method=PaymentMethod.VNPAY,
                    status=PaymentStatus.PAID,
                    amount=Decimal("100000.00"),
                )
            )
            db.commit()
            stale_id, fresh_id = stale.id, fresh.id

        r_exp = client.post(
            "/api/v1/admin/orders/auto-expire-pending", headers=_hdr(adm_id)
        )
        assert r_exp.status_code == 200, r_exp.text
        res = r_exp.json()
        assert res["timeout_seconds"] == 300
        assert res["expired_count"] == 1
        assert res["expired_order_ids"] == [stale_id]

        with SessionTesting() as db:
            assert db.get(Order, stale_id).status == OrderStatus.CANCELLED
            assert db.get(Order, fresh_id).status == OrderStatus.PENDING_CONFIRMATION
            cust_wallet = db.scalar(select(Wallet).where(Wallet.user_id == cust_id))
            assert cust_wallet.balance == Decimal("100000.00")


def test_unified_auth_modal_and_ui_markers_all_portals():
    pages = [
        ("/", ("auth-portal.js",)),
        (
            "/checkout",
            ("auth-portal.js", 'data-customer-view="checkout"', "customer-layout.js"),
        ),
        (
            "/order-history",
            ("auth-portal.js", 'data-customer-view="history"', "customer-layout.js"),
        ),
        (
            "/profile",
            ("auth-portal.js", 'data-customer-view="profile"', "customer-layout.js"),
        ),
        ("/restaurant/orders", ("auth-portal.js", "restaurant-portal.js")),
        ("/driver/order-board", ("auth-portal.js", 'data-driver-view="board"')),
        (
            "/driver/earnings",
            ("auth-portal.js", 'data-driver-view="earnings"', "driver-portal.js"),
        ),
        ("/admin/dashboard", ("auth-portal.js", "admin-portal.js")),
        (
            "/admin/billing-config",
            ("auth-portal.js", 'data-admin-view="fees"', "admin-portal.js"),
        ),
        ("/admin/orders-monitor", ("auth-portal.js", 'data-admin-view="orders"')),
    ]
    with TestClient(app) as client:
        for path, markers in pages:
            resp = client.get(path)
            assert resp.status_code == 200, f"{path} returned {resp.status_code}"
            assert (
                resp.text.count('id="modal_login"') == 1
            ), f"{path} modal_login count != 1"
            assert (
                resp.text.count('id="modal_register"') == 1
            ), f"{path} modal_register count != 1"
            for m in markers:
                assert m in resp.text, f"{path} missing marker '{m}'"
