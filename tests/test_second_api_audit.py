"""Business regressions for the three-group review (real Postgres and PostGIS)."""

from datetime import timedelta
from decimal import Decimal
import hashlib
import pytest
from fastapi import HTTPException
from sqlalchemy import event, func, select, update
from app.model.customer import Voucher
from app.model.entities import (
    Delivery,
    Driver,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
    User,
    Wallet,
    WalletTransaction,
    WalletTxType,
    utcnow,
)
from app.model.operations import AuditLog, DriverOffer, PaymentIntent
from app.services.auth import issue_token
from tests.test_customer_api import add_item, CHECKOUT, P
from tests.test_driver_admin_api import (
    new_order,
    new_driver,
    go_online,
    accept,
    pickup,
    D,
    A,
)

M = "/api/v1/merchant"
AUTH = "/api/v1/auth"


def hdr(uid):
    return {"Authorization": "Bearer " + issue_token(uid)}


@pytest.mark.parametrize("role", ["driver", "merchant"])
def test_pending_registration_has_no_tokens(client, role):
    r = client.post(
        AUTH + "/register",
        json={
            "username": "Tên trùng được phép",
            "email": role + "@new.test",
            "phone": "0912222333",
            "password": "Pass1234!",
            "role": role,
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert (
        body["approval_required"]
        and body["access_token"] is None
        and body["refresh_token"] is None
    )
    assert (
        client.post(
            AUTH + "/login",
            json={"username": role + "@new.test", "password": "Pass1234!"},
        ).status_code
        == 403
    )


def test_login_names_rejected_and_email_phone_share_lockout(client):
    with client.db_factory() as db:
        u = db.get(User, 4)
        name, email, phone = u.full_name, u.email, u.phone
    assert (
        client.post(
            AUTH + "/login", json={"username": name, "password": "12345678"}
        ).status_code
        == 401
    )
    for i in range(5):
        r = client.post(
            AUTH + "/login",
            json={"username": email if i % 2 else phone, "password": "Wrong1234!"},
        )
        assert r.status_code == (429 if i == 4 else 401)
    for identifier in (email.upper(), phone):
        assert (
            client.post(
                AUTH + "/login", json={"username": identifier, "password": "12345678"}
            ).status_code
            == 429
        )


@pytest.mark.parametrize("method", ["COD", "WALLET"])
@pytest.mark.parametrize(
    "path,actor", [("customer", 4), ("admin", 1), ("merchant", 2), ("expiry", 1)]
)
def test_all_cancellation_paths_restore_voucher_once(client, method, path, actor):
    add_item(client)
    with client.db_factory() as db:
        old_uses = db.get(Voucher, "DEMO10").used_count
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == 4))
        before = wallet.balance
    created = client.post(P + "/orders", json={**CHECKOUT, "payment_method": method})
    assert created.status_code == 201, created.text
    oid = created.json()["id"]

    def cancel():
        if path == "expiry":
            return client.post(
                A + "/orders/auto-expire-pending", headers=hdr(1), json={}
            )
        if path == "merchant":
            return client.patch(
                M + f"/orders/{oid}/status",
                headers=hdr(actor),
                json={"status": "REJECTED", "reason": "Tạm hết nguyên liệu"},
            )
        return client.post(
            f"/api/v1/{path}/orders/{oid}/cancel",
            headers=hdr(actor),
            json={"reason": "Đặt nhầm địa chỉ"},
        )

    if path == "expiry":
        with client.db_factory() as db:
            db.get(Order, oid).created_at = utcnow() - timedelta(minutes=10)
            db.commit()
    for _ in range(2):
        r = cancel()
        assert r.status_code == 200, r.text
    with client.db_factory() as db:
        assert db.get(Voucher, "DEMO10").used_count == old_uses
        assert db.scalar(select(Wallet).where(Wallet.user_id == 4)).balance == before
        refund_count = db.scalar(
            select(func.count(WalletTransaction.id)).where(
                WalletTransaction.order_id == oid,
                WalletTransaction.tx_type == WalletTxType.REFUND,
            )
        )
        assert refund_count == (1 if method == "WALLET" else 0)
        payment = db.scalar(select(Payment).where(Payment.order_id == oid))
        assert payment.status == (
            PaymentStatus.REFUNDED if method == "WALLET" else PaymentStatus.FAILED
        )


def test_customer_cancel_ownership_and_confirmation_race_guard(client):
    add_item(client)
    oid = client.post(P + "/orders", json=CHECKOUT).json()["id"]
    other = client.post(
        AUTH + "/register",
        json={
            "username": "Other customer",
            "email": "other-cancel@test.vn",
            "phone": "0901234555",
            "password": "Pass1234!",
            "role": "customer",
        },
    ).json()["user"]["id"]
    assert (
        client.post(
            P + f"/orders/{oid}/cancel", headers=hdr(other), json={}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            M + f"/orders/{oid}/status", headers=hdr(2), json={"status": "PREPARING"}
        ).status_code
        == 200
    )
    assert client.post(P + f"/orders/{oid}/cancel", json={}).status_code == 409
    from app.services.admin import cancel_order

    with client.db_factory() as db:
        result = cancel_order(
            db,
            db.get(User, 1),
            oid,
            "expire",
            pending_only=True,
            expires_before=utcnow(),
        )
        assert result["skipped"]
        assert db.get(Order, oid).status == OrderStatus.PREPARING


def test_driver_bonus_is_separate_from_commission_and_platform_subsidy(client):
    oid = new_order(client)
    uid, did = new_driver(client)
    with client.db_factory() as db:
        db.execute(update(Driver).where(Driver.id != did).values(is_online=False))
        db.commit()
    go_online(client, uid)
    r = client.post(
        A + f"/orders/{oid}/redispatch",
        headers=hdr(1),
        json={"radius_km": 8, "bonus": 100000, "reason": "Thưởng điều phối"},
    )
    assert r.status_code == 200, r.text
    accept(client, oid)
    pickup(client, oid)
    assert (
        client.post(
            D + f"/orders/{oid}/complete", json={"cod_collected": True}
        ).status_code
        == 200
    )
    earning = client.get(D + "/earnings").json()
    trip = next(x for x in earning["items"] if x["order_id"] == oid)
    assert trip["driver_bonus"] == 100000 and trip["commission"] >= 0
    assert (
        trip["net_earning"]
        == trip["shipping_fee"] - trip["commission"] + trip["driver_bonus"]
    )
    assert earning["driver_bonus"] >= 100000 and earning["platform_commission"] >= 0
    report = client.get(A + "/reports/overview", headers=hdr(1)).json()
    assert report["driver_bonus_subsidy"] >= 100000
    assert (
        report["net_fee_after_subsidies"]
        == report["platform_fee_revenue"]
        - report["voucher_subsidy"]
        - report["driver_bonus_subsidy"]
    )


def test_wallet_never_creates_gateway_intent_and_disabled_sandbox_returns_501(
    client, monkeypatch
):
    with client.db_factory() as db:
        before = db.scalar(select(func.count()).select_from(PaymentIntent))
    monkeypatch.setenv("ENABLE_SANDBOX_PAYMENTS", "true")
    assert (
        client.post(
            "/api/v1/payments/sandbox/token",
            json={"payment_method": "WALLET", "amount": 1000},
        ).status_code
        == 422
    )
    with client.db_factory() as db:
        assert db.scalar(select(func.count()).select_from(PaymentIntent)) == before
    monkeypatch.setenv("ENABLE_SANDBOX_PAYMENTS", "false")
    monkeypatch.setenv("ENABLE_SANDBOX_WALLET", "false")
    assert (
        client.post(
            "/api/v1/payments/sandbox/token",
            json={"payment_method": "MOMO", "amount": 1000},
        ).status_code
        == 501
    )
    for suffix in ("topup", "withdraw"):
        assert (
            client.post("/api/v1/wallet/" + suffix, json={"amount": 1000}).status_code
            == 501
        )


def test_category_crud_scoped_conflicts_and_merchant_order_pagination(client):
    r = client.post(M + "/categories", headers=hdr(2), json={"name": "Danh mục mới"})
    assert r.status_code == 201, r.text
    cid = r.json()["category"]["id"]
    assert (
        client.put(
            M + f"/categories/{cid}",
            headers=hdr(2),
            json={"name": "Danh mục sửa", "display_order": 2},
        ).status_code
        == 200
    )
    assert client.put(
        M + f"/categories/{cid}", headers=hdr(3), json={"name": "Không thuộc quán"}
    ).status_code in (403, 404)
    assert client.delete(M + "/categories/1", headers=hdr(2)).status_code == 409
    assert client.delete(M + f"/categories/{cid}", headers=hdr(2)).status_code == 200
    assert client.delete(M + f"/categories/{cid}", headers=hdr(2)).status_code == 404
    r = client.get(M + "/orders?page=1&page_size=1", headers=hdr(2))
    assert r.status_code == 200 and len(r.json()["orders"]) <= 1
    assert r.json()["page_size"] == 1 and "total_pages" in r.json()
    assert (
        client.get(
            M + "/orders?from_date=2026-11-25&to_date=2026-11-20", headers=hdr(2)
        ).status_code
        == 422
    )
    assert client.get(M + "/orders?status=ACTIVE", headers=hdr(2)).status_code == 200


def test_eligible_uses_postgis_and_redispatch_starts_new_budget(client):
    oid = new_order(client)
    uid, _ = new_driver(client)
    go_online(client, uid)
    sql = []
    with client.db_factory() as db:
        bind = db.get_bind()

        def record(conn, cursor, statement, params, context, many):
            sql.append(statement)

        event.listen(bind, "before_cursor_execute", record)
        try:
            from app.services.interventions import AdminInterventionService

            # Name follows existing service class.
            result = AdminInterventionService.eligible(db, oid)
        finally:
            event.remove(bind, "before_cursor_execute", record)
    assert any("ST_DWithin" in x for x in sql)
    assert result["items"]
    # Exhaust all three old-generation invitations before a real admin redispatch.
    stale_drivers = [new_driver(client)[1] for _ in range(2)]
    with client.db_factory() as db:
        old_gen = db.get(Order, oid).dispatch_generation
        for row in db.scalars(select(DriverOffer).where(DriverOffer.order_id == oid)):
            row.status = "EXPIRED"
        for did in stale_drivers:
            db.add(
                DriverOffer(
                    order_id=oid,
                    driver_id=did,
                    status="EXPIRED",
                    dispatch_generation=old_gen,
                    expires_at=utcnow() - timedelta(minutes=1),
                )
            )
        db.execute(update(Driver).values(is_online=False))
        db.commit()
        assert (
            db.scalar(
                select(func.count(DriverOffer.id)).where(DriverOffer.order_id == oid)
            )
            >= 3
        )
    r = client.post(
        A + f"/orders/{oid}/redispatch",
        headers=hdr(1),
        json={"radius_km": 8, "bonus": 0, "reason": "Mở lại đợt điều phối"},
    )
    assert r.status_code == 200 and r.json()["offered_driver_ids"] == []
    # Push-dispatch must ignore the exhausted historical generation as well.
    uid2, did2 = new_driver(client)
    with client.db_factory() as db:
        from app.services.driver import dispatch_order_to_nearby_drivers

        drv = db.get(Driver, did2)
        drv.is_online = True
        drv.current_latitude, drv.current_longitude = 10.778921, 106.691405
        drv.last_active_at = utcnow()
        db.commit()
        assert db.get(Order, oid).dispatch_generation == old_gen + 1
        assert did2 in dispatch_order_to_nearby_drivers(db, oid)
    # Pull scan from another driver's GPS update uses the same generation budget.
    uid3, _ = new_driver(client)
    data = go_online(client, uid3)
    assert oid in [x["order_id"] for x in data["offers"]]


def test_maintenance_expires_and_deletes_only_unused_expired_intents(client):
    from app.services.maintenance import MaintenanceService

    add_item(client)
    oid = client.post(P + "/orders", json=CHECKOUT).json()["id"]
    with client.db_factory() as db:
        db.get(Order, oid).created_at = utcnow() - timedelta(minutes=10)
        for token, delta, used in [
            ("unused", -1, None),
            ("fresh", 5, None),
            ("used", -1, oid),
        ]:
            db.add(
                PaymentIntent(
                    token_hash=hashlib.sha256(token.encode()).hexdigest(),
                    user_id=4,
                    method="MOMO",
                    amount=1000,
                    expires_at=utcnow() + timedelta(minutes=delta),
                    used_order_id=used,
                )
            )
        db.commit()
    result = MaintenanceService.run_once(client.db_factory, actor_id=1)
    assert oid in result["expired_order_ids"] and result["deleted_payment_intents"] == 1
    with client.db_factory() as db:
        assert db.get(PaymentIntent, hashlib.sha256(b"fresh").hexdigest())
        assert db.get(PaymentIntent, hashlib.sha256(b"used").hexdigest())


def test_cancel_notifies_kitchen_driver_customer_admin_after_commit(
    client, monkeypatch
):
    oid = new_order(client)
    uid, did = new_driver(client)
    go_online(client, uid)
    accept(client, oid)
    from app.services import gps_hub
    from Routers.Restaurant import ws_manager

    events = []
    monkeypatch.setattr(
        gps_hub, "notify_order", lambda order_id: events.append(("customer", order_id))
    )
    monkeypatch.setattr(
        gps_hub,
        "push_to_driver_sync",
        lambda driver_id, p: events.append(("driver", driver_id, p)),
    )
    monkeypatch.setattr(
        gps_hub, "broadcast_admin_sync", lambda p: events.append(("admin", p))
    )
    monkeypatch.setattr(
        ws_manager, "broadcast_sync", lambda p: events.append(("kitchen", p))
    )
    r = client.post(
        A + f"/orders/{oid}/cancel", headers=hdr(1), json={"reason": "Quán gặp sự cố"}
    )
    assert r.status_code == 200, r.text
    assert {e[0] for e in events} == {"customer", "driver", "admin", "kitchen"}
    assert next(e for e in events if e[0] == "driver")[1:] == (
        did,
        {
            "event": "TRIP_UPDATED",
            "order_id": oid,
            "restaurant_id": 1,
            "status": "CANCELLED",
            "order_code": r.json().get(
                "order_code",
                client.get(P + f"/orders/{oid}", headers=hdr(4)).json()["order_code"],
            ),
            "trip": None,
        },
    )


def test_customer_cancel_pushes_real_kitchen_websocket(client):
    add_item(client)
    oid = client.post(P + "/orders", json=CHECKOUT).json()["id"]
    with client.websocket_connect("/ws/restaurant/orders") as ws:
        ws.send_json({"token": issue_token(2)})
        assert ws.receive_json()["event"] == "CONNECTED"
        assert client.post(P + f"/orders/{oid}/cancel", json={}).status_code == 200
        event = ws.receive_json()
        assert (
            event["event"] == "ORDER_UPDATED"
            and event["order_id"] == oid
            and event["status"] == "CANCELLED"
        )


def test_failed_cancellation_rolls_back_wallet_voucher_and_status(client, monkeypatch):
    from app.services import audit

    add_item(client)
    oid = client.post(
        P + "/orders", json={**CHECKOUT, "payment_method": "WALLET"}
    ).json()["id"]
    with client.db_factory() as db:
        balance = db.scalar(select(Wallet).where(Wallet.user_id == 4)).balance
        used = db.get(Voucher, "DEMO10").used_count

    def fail(*args, **kwargs):
        raise HTTPException(503, "Sổ kiểm toán tạm lỗi")

    monkeypatch.setattr(audit, "record", fail)
    assert client.post(P + f"/orders/{oid}/cancel", json={}).status_code == 503
    with client.db_factory() as db:
        assert db.get(Order, oid).status == OrderStatus.PENDING_CONFIRMATION
        assert db.get(Voucher, "DEMO10").used_count == used
        assert db.scalar(select(Wallet).where(Wallet.user_id == 4)).balance == balance
        assert not db.scalar(
            select(WalletTransaction.id).where(
                WalletTransaction.order_id == oid,
                WalletTransaction.tx_type == WalletTxType.REFUND,
            )
        )


def test_optional_background_runner_ticks_and_stops(monkeypatch):
    from threading import Event
    from fastapi.testclient import TestClient
    from mainsever import app
    from app.services.maintenance import MaintenanceService

    tick = Event()
    monkeypatch.setenv("ENABLE_BACKGROUND_MAINTENANCE", "true")
    monkeypatch.setenv("MAINTENANCE_INTERVAL_SECONDS", "1")
    monkeypatch.setenv("MAINTENANCE_ACTOR_ID", "")
    monkeypatch.setattr(MaintenanceService, "run_once", lambda **kw: tick.set())
    with TestClient(app):
        assert tick.wait(3)
