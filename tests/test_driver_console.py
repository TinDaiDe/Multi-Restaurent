"""Driver current-trip integrity, original demo repair and fare presentation contracts."""

from decimal import Decimal
from pathlib import Path
from sqlalchemy import select, text
from app.model.entities import (
    Delivery,
    DeliveryStatus,
    Driver,
    Order,
    OrderStatus,
    Payment,
    Wallet,
    WalletTransaction,
    utcnow,
)
from app.model.operations import SystemConfig
from app.services.auth import issue_token
from tests.test_driver_admin_api import (
    as_user,
    new_driver,
    new_order,
    go_online,
    accept,
    pickup,
    image_bytes,
    D,
)

MIGRATION = (
    Path(__file__).resolve().parents[1] / "migrations/014_driver_demo_orphan.sql"
)
MARKER = "DEMO_DRIVER_ORPHAN_V14_MIGRATED"


def legacy_demo(client):
    with client.db_factory() as db:
        order = db.get(Order, 3)
        delivery = db.scalar(select(Delivery).where(Delivery.order_id == 3))
        if delivery:
            db.delete(delivery)
        order.driver_id = 1
        db.get(Driver, 1).is_busy = True
        marker = db.get(SystemConfig, MARKER)
        if marker:
            db.delete(marker)
        db.commit()


def test_fresh_demo_has_no_automatically_assigned_trip(client):
    as_user(client, 3)
    current = client.get(D + "/orders/current").json()
    assert current["trip"] is None and current["driver"]["is_busy"] is False
    assert current["driver"]["assignment_issues"] == []
    with client.db_factory() as db:
        assert all(db.get(Order, i).driver_id is None for i in (2, 3))
        assert all(
            db.scalar(select(Delivery).where(Delivery.order_id == i)).status
            == DeliveryStatus.BROADCASTING
            for i in (2, 3)
        )


def test_orphan_does_not_become_fake_trip_or_allow_second_accept(client):
    legacy_demo(client)
    as_user(client, 3)
    current = client.get(D + "/orders/current").json()
    assert current["trip"] is None
    assert current["driver"]["is_busy"] and current["offers"] == []
    assert current["driver"]["assignment_issues"][0]["order_code"] == "ORD-2026-087"
    assert "thiếu phiên" in current["driver"]["assignment_issues"][0]["reason"]
    assert (
        client.patch(
            D + "/orders/3/step", json={"step": "ARRIVED_AT_STORE"}
        ).status_code
        == 409
    )
    with client.db_factory() as db:
        assert db.scalar(select(Delivery).where(Delivery.order_id == 3)) is None


def test_matching_live_delivery_required_for_current(client):
    uid, did = new_driver(client)
    with client.db_factory() as db:
        db.get(Order, 3).driver_id = did
        delivery = db.scalar(select(Delivery).where(Delivery.order_id == 3))
        delivery.driver_id = 1
        delivery.status = DeliveryStatus.ASSIGNED
        db.commit()
    as_user(client, uid)
    data = client.get(D + "/orders/current").json()
    assert data["trip"] is None and data["offers"] == [] and data["driver"]["is_busy"]
    assert "không khớp" in data["driver"]["assignment_issues"][0]["reason"]


def test_original_demo_repair_preserves_money_valid_trip_and_is_idempotent(client):
    legacy_demo(client)
    with client.db_factory() as db:
        o = db.get(Order, 2)
        o.driver_id = 1
        d = db.scalar(select(Delivery).where(Delivery.order_id == 2))
        d.driver_id = 1
        d.status = DeliveryStatus.ASSIGNED
        d.assigned_at = utcnow()
        before_wallets = [
            (w.id, w.balance, w.locked_balance)
            for w in db.scalars(select(Wallet).order_by(Wallet.id))
        ]
        before_payments = [
            (p.id, p.amount, p.status)
            for p in db.scalars(select(Payment).order_by(Payment.id))
        ]
        db.execute(text(MIGRATION.read_text()))
        db.commit()
        assert db.get(Order, 3).driver_id is None
        restored = db.scalar(select(Delivery).where(Delivery.order_id == 3))
        assert (
            restored.status == DeliveryStatus.BROADCASTING
            and restored.driver_id is None
        )
        assert restored.driver_net_earning == Decimal("13500")
        assert db.get(Order, 2).driver_id == 1 and d.status == DeliveryStatus.ASSIGNED
        assert [
            (w.id, w.balance, w.locked_balance)
            for w in db.scalars(select(Wallet).order_by(Wallet.id))
        ] == before_wallets
        assert [
            (p.id, p.amount, p.status)
            for p in db.scalars(select(Payment).order_by(Payment.id))
        ] == before_payments
        delivery_id = restored.id
        db.execute(text(MIGRATION.read_text()))
        db.commit()
        assert (
            db.scalar(select(Delivery).where(Delivery.order_id == 3)).id == delivery_id
        )
    as_user(client, 3)
    assert client.get(D + "/orders/current").json()["trip"]["order_id"] == 2
    pickup(client, 2)
    result = client.post(
        D + "/orders/2/complete",
        data={"cod_collected": "false"},
        files={"proof": ("proof.png", image_bytes(), "image/png")},
    )
    assert result.status_code == 200, result.text
    data = client.get(D + "/orders/current").json()
    assert data["trip"] is None and not data["driver"]["is_busy"]
    assert data["driver"]["assignment_issues"] == []
    assert all(o["order_id"] != 2 for o in data["offers"])
    # The repaired order is only a new offer, never automatically the next trip.
    offered = go_online(client, 3)
    assert any(o["order_id"] == 3 for o in offered["offers"])
    with client.db_factory() as db:
        db.get(Order, 3).status = OrderStatus.READY_FOR_PICKUP
        db.commit()
    assert accept(client, 3)["trip"]["estimated_net_earning"] == 13500
    pickup(client, 3)
    done = client.post(
        D + "/orders/3/complete",
        files={"proof": ("proof.png", image_bytes(), "image/png")},
    )
    assert done.status_code == 200, done.text
    assert client.get(D + "/orders/current").json()["trip"] is None


def test_repair_does_not_touch_unrelated_assignment(client):
    legacy_demo(client)
    with client.db_factory() as db:
        db.get(Order, 3).order_code = "REAL-CUSTOM-ORDER"
        db.execute(text(MIGRATION.read_text()))
        db.commit()
        assert db.get(Order, 3).driver_id == 1
        assert db.scalar(select(Delivery).where(Delivery.order_id == 3)) is None


def test_prepaid_zero_collection_has_positive_fare_and_income(client):
    oid = new_order(client, prepaid=True)
    uid, did = new_driver(client)
    with client.db_factory() as db:
        db.get(Order, oid).driver_bonus = Decimal("3000")
        db.commit()
    data = go_online(client, uid)
    offer = next(o for o in data["offers"] if o["order_id"] == oid)
    assert offer["cod_amount"] == 0 and offer["payment_status"] == "PAID"
    assert offer["delivery_fee"] == 15000 and offer["platform_commission"] == 1500
    assert offer["driver_bonus"] == 3000 and offer["estimated_net_earning"] == 16500
    t = accept(client, oid)["trip"]
    assert t["cod_amount_due"] == 0 and t["estimated_net_earning"] == 16500
    assert t["delivery_distance_km"] is not None
    pickup(client, oid)
    r = client.post(
        D + f"/orders/{oid}/complete",
        files={"proof": ("proof.png", image_bytes(), "image/png")},
    )
    assert r.status_code == 200, r.text
    after = client.get(D + "/orders/current").json()
    assert after["trip"] is None and not after["driver"]["is_busy"]
    assert client.post(
        D + f"/orders/{oid}/complete",
        files={"proof": ("proof.png", image_bytes(), "image/png")},
    ).json()["idempotent"]
    with client.db_factory() as db:
        entries = list(
            db.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.order_id == oid,
                    WalletTransaction.wallet_id
                    == db.scalar(select(Wallet.id).where(Wallet.user_id == uid)),
                )
            )
        )
        assert len(entries) == 1 and entries[0].amount == Decimal("16500")
