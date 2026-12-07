from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.model.entities import (Delivery, DeliveryStatus, Driver, Order, OrderStatus, Payment, PaymentMethod,
                                PaymentStatus, Restaurant, User, UserRole, UserStatus, Wallet,
                                WalletOwner, WalletTransaction, WalletTxType, utcnow)
from app.model.operations import AuditLog, DriverOffer, FeeSettings
from app.services.auth import issue_token
from app.services.fees import shipping_fee

C = "/api/v1/customer"
D = "/api/v1/driver"
A = "/api/v1/admin"
GPS = {"latitude": 10.778921, "longitude": 106.691405}
ADDRESS = {"address": "124 Nguyễn Thị Minh Khai, Quận 3", **GPS}
ITEM = {"dish_id": 1, "quantity": 1, "selected_toppings": [{"group": "Khẩu phần", "option": "Vừa"}]}


def as_user(client, user_id):
    client.headers["Authorization"] = "Bearer " + issue_token(user_id)


def new_driver(client, *, balance=1000000, status=UserStatus.ACTIVE):
    suffix = uuid4().hex[:10]
    with client.db_factory() as db:
        user = User(full_name="Driver test " + suffix, email=suffix + "@example.com", phone="08" + str(int(suffix, 16))[:12],
                    password_hash="-", role=UserRole.DRIVER, status=status)
        db.add(user)
        db.flush()
        driver = Driver(user_id=user.id, license_plate="59F1-test", is_online=False)
        wallet = Wallet(user_id=user.id, owner_type=WalletOwner.DRIVER, balance=balance, locked_balance=0, min_required_balance=0)
        db.add_all([driver, wallet])
        db.commit()
        return user.id, driver.id


def new_order(client, *, prepaid=False):
    as_user(client, 4)
    assert client.post(C + "/cart/items", json=ITEM).status_code == 201
    response = client.post(C + "/orders", json={"delivery_address": ADDRESS, "payment_method": "COD"})
    assert response.status_code == 201, response.text
    order_id = response.json()["id"]
    with client.db_factory() as db:
        order = db.get(Order, order_id)
        order.status = OrderStatus.READY_FOR_PICKUP
        if prepaid:
            order.payment_method, order.payment_status = PaymentMethod.VNPAY, PaymentStatus.PAID
            for payment in order.payments:
                payment.method, payment.status, payment.paid_at = PaymentMethod.VNPAY, PaymentStatus.PAID, utcnow()
        db.commit()
    return order_id


def go_online(client, user_id):
    as_user(client, user_id)
    assert client.patch(D + "/status", json={"is_online": True}).status_code == 200
    response = client.post(D + "/location", json=GPS)
    assert response.status_code == 200, response.text
    return response.json()


def accept(client, order_id):
    response = client.post(D + f"/orders/{order_id}/response", json={"action": "ACCEPT"})
    assert response.status_code == 200, response.text
    return response.json()


def pickup(client, order_id):
    response = client.patch(D + f"/orders/{order_id}/step", json={"step": "ARRIVED_AT_STORE"})
    assert response.status_code == 200, response.text
    response = client.patch(D + f"/orders/{order_id}/step", json={"step": "PICKED_UP"})
    assert response.status_code == 200, response.text


def image_bytes():
    output = BytesIO()
    Image.new("RGB", (4, 4), "green").save(output, format="PNG")
    return output.getvalue()


def fees_payload(client):
    fields = {"version", "base_fee", "base_distance_km", "per_km_fee", "night_surcharge", "night_start_hour", "night_end_hour",
              "restaurant_commission_rate", "driver_commission_rate"}
    return {key: value for key, value in client.get(A + "/settings/fees").json().items() if key in fields}


def test_driver_status_gps_offer_current_and_cod_completion(client):
    order_id = new_order(client)
    user_id, driver_id = new_driver(client)
    response = go_online(client, user_id)
    offers = response["offers"]
    assert order_id in [o["order_id"] for o in offers]
    assert all(0 < o["seconds_remaining"] <= 30 for o in offers)
    with client.db_factory() as db:
        point = db.execute(select(func.ST_X(Driver.geom), func.ST_Y(Driver.geom)).where(Driver.id == driver_id)).one()
        assert point == (GPS["longitude"], GPS["latitude"])
        assert db.get(Driver, driver_id).last_active_at is not None
    trip = accept(client, order_id)["trip"]
    assert trip["cod_amount_due"] == 67000 and trip["pickup"]["address"]
    assert client.get(D + "/orders/current").json()["trip"]["order_id"] == order_id
    assert client.post(D + f"/orders/{order_id}/response", json={"action": "ACCEPT"}).json()["idempotent"]
    assert client.patch(D + f"/orders/{order_id}/step", json={"step": "PICKED_UP"}).status_code == 409
    assert client.post(D + f"/orders/{order_id}/complete", json={"cod_collected": True}).status_code == 409
    pickup(client, order_id)
    assert client.patch(D + f"/orders/{order_id}/step", json={"step": "ARRIVED_AT_STORE"}).status_code == 409
    assert client.post(D + f"/orders/{order_id}/complete", json={}).status_code == 422
    completed = client.post(D + f"/orders/{order_id}/complete", json={"cod_collected": True})
    assert completed.status_code == 200, completed.text
    assert completed.json()["trip"]["status"] == "DELIVERED"
    again = client.post(D + f"/orders/{order_id}/complete", json={"cod_collected": True})
    assert again.json()["idempotent"]
    with client.db_factory() as db:
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == user_id))
        assert wallet.balance == Decimal("946500.00")  # +13500 income -67000 COD collected
        assert wallet.locked_balance == 0
        assert db.get(Driver, driver_id).wallet_balance == wallet.balance
        entries = list(db.scalars(select(WalletTransaction).where(WalletTransaction.order_id == order_id)))
        assert len(entries) == 3
        assert {e.tx_type for e in entries} == {WalletTxType.DELIVERY_EARNING, WalletTxType.COD_DEDUCTION, WalletTxType.RESTAURANT_PAYOUT}
    earnings = client.get(D + "/earnings").json()
    assert earnings["completed_trips"] == 1 and earnings["net_earnings"] == 13500
    assert earnings["platform_commission"] == 1500 and earnings["cod_collected"] == 67000
    assert client.get(D + "/orders/current").json()["trip"] is None
    as_user(client, 4)
    tracking = client.get(C + f"/orders/{order_id}/tracking").json()
    assert tracking["status"] == "DELIVERED" and not tracking["location_available"]
    as_user(client, 1)
    audit = client.get(A + "/audit-logs?action=DELIVERY_COMPLETED").json()
    assert audit["total"] == 1


def test_customer_tracking_receives_real_driver_gps(client):
    order_id = new_order(client)
    user_id, _ = new_driver(client)
    go_online(client, user_id)
    accept(client, order_id)
    updated = {"latitude": 10.7795, "longitude": 106.6921}
    assert client.post(D + "/location", json=updated).status_code == 200
    as_user(client, 4)
    tracking = client.get(C + f"/orders/{order_id}/tracking").json()
    assert tracking["driver"]["latitude"] == updated["latitude"]
    assert tracking["driver"]["longitude"] == updated["longitude"]


def test_prepaid_completion_requires_private_uploaded_image(client):
    order_id = new_order(client, prepaid=True)
    user_id, _ = new_driver(client, balance=0)
    go_online(client, user_id)
    accept(client, order_id)
    pickup(client, order_id)
    assert client.post(D + f"/orders/{order_id}/complete", json={}).status_code == 422
    bad = client.post(D + f"/orders/{order_id}/complete", files={"proof": ("fake.jpg", b"bad file", "image/jpeg")})
    assert bad.status_code == 422
    completed = client.post(D + f"/orders/{order_id}/complete", files={"proof": ("delivered.png", image_bytes(), "image/png")})
    assert completed.status_code == 200, completed.text
    proof_url = completed.json()["trip"]["proof_image_url"]
    assert client.get(proof_url).status_code == 200
    as_user(client, 4)
    assert client.get(proof_url).headers["content-type"] == "image/jpeg"
    assert client.get(proof_url).headers["cache-control"] == "private, no-store"
    other, _ = new_driver(client)
    as_user(client, other)
    assert client.get(proof_url).status_code == 404
    with client.db_factory() as db:
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == user_id))
        assert wallet.balance == 13500 and wallet.locked_balance == 0


@pytest.mark.parametrize("invalid", [{"latitude": 91, "longitude": 106}, {"latitude": 10}, {"latitude": "nan", "longitude": 106}])
def test_invalid_gps(client, invalid):
    user_id, _ = new_driver(client)
    as_user(client, user_id)
    assert client.post(D + "/location", json=invalid).status_code == 422


def test_decline_timeout_and_replay(client):
    order_id = new_order(client)
    user_id, driver_id = new_driver(client)
    go_online(client, user_id)
    result = client.post(D + f"/orders/{order_id}/response", json={"action": "DECLINE"})
    assert result.status_code == 200
    assert client.post(D + f"/orders/{order_id}/response", json={"action": "DECLINE"}).json()["idempotent"]
    assert client.post(D + f"/orders/{order_id}/response", json={"action": "ACCEPT"}).status_code == 409
    client.post(D + "/location", json=GPS)
    assert order_id not in [o["order_id"] for o in client.get(D + "/orders/current").json()["offers"]]
    other_id = new_order(client)
    go_online(client, user_id)
    with client.db_factory() as db:
        offer = db.scalar(select(DriverOffer).where(DriverOffer.order_id == other_id, DriverOffer.driver_id == driver_id))
        offer.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert client.post(D + f"/orders/{other_id}/response", json={"action": "ACCEPT"}).status_code == 409
    as_user(client, 1)
    incidents = client.get(A + "/orders/incidents?kind=NO_DRIVER_ACCEPTED").json()
    assert {order_id, other_id}.issubset({row["order_id"] for row in incidents["items"]})


def test_no_offer_and_insufficient_cod_funds(client):
    order_id = new_order(client)
    user_id, driver_id = new_driver(client, balance=0)
    as_user(client, user_id)
    assert client.post(D + f"/orders/{order_id}/response", json={"action": "ACCEPT"}).status_code == 404
    go_online(client, user_id)
    assert client.post(D + f"/orders/{order_id}/response", json={"action": "ACCEPT"}).status_code == 409
    with client.db_factory() as db:
        assert db.get(Order, order_id).driver_id is None
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == user_id))
        assert wallet.locked_balance == 0
        wallet.balance = 100000
        db.get(Driver, driver_id).last_active_at = utcnow() - timedelta(minutes=5)
        db.commit()
    assert client.post(D + f"/orders/{order_id}/response", json={"action": "ACCEPT"}).status_code == 409


def test_step_delivered_cannot_bypass_cod_confirmation(client):
    order_id = new_order(client)
    user_id, _ = new_driver(client)
    go_online(client, user_id)
    accept(client, order_id)
    pickup(client, order_id)
    assert client.patch(D + f"/orders/{order_id}/step", json={"step": "DELIVERED"}).status_code == 422
    response = client.patch(D + f"/orders/{order_id}/step", json={"step": "DELIVERED", "cod_collected": True})
    assert response.status_code == 200, response.text


def test_preparing_order_cannot_be_picked_up(client):
    order_id = new_order(client)
    with client.db_factory() as db:
        db.get(Order, order_id).status = OrderStatus.PREPARING
        db.commit()
    user_id, _ = new_driver(client)
    go_online(client, user_id)
    accept(client, order_id)
    assert client.patch(D + f"/orders/{order_id}/step", json={"step": "ARRIVED_AT_STORE"}).status_code == 200
    assert client.patch(D + f"/orders/{order_id}/step", json={"step": "PICKED_UP"}).status_code == 409


@pytest.mark.parametrize("route", ["/users", "/orders/incidents", "/audit-logs", "/dispatch/map", "/reports/overview", "/settings/fees"])
def test_admin_views_block_customers(client, route):
    assert client.get(A + route).status_code == 403
    client.headers.pop("Authorization")
    assert client.get(A + route).status_code == 401


def test_role_separation_for_mutations(client):
    assert client.patch(D + "/status", json={"is_online": True}).status_code == 403
    assert client.post(D + "/location", json=GPS).status_code == 403
    assert client.patch(A + "/users/3/status", json={"status": "SUSPENDED", "reason": "Test block"}).status_code == 403
    assert client.post(A + "/orders/4/cancel", json={"reason": "Test block"}).status_code == 403
    assert client.put(A + "/settings/fees", json={}).status_code == 403
    as_user(client, 1)
    assert client.get(D + "/orders/current").status_code == 403
    assert client.get(C + "/cart").status_code == 403


def test_admin_approval_suspension_and_user_filters(client):
    user_id, driver_id = new_driver(client, status=UserStatus.PENDING_APPROVAL)
    as_user(client, user_id)
    assert client.get(D + "/orders/current").status_code == 403
    as_user(client, 1)
    users = client.get(A + "/users?role=driver&status=PENDING_APPROVAL").json()
    assert user_id in [u["id"] for u in users["items"]]
    assert all("password_hash" not in u for u in users["items"])
    assert (
        client.patch(
            A + f"/users/{user_id}/status",
            json={"status": "ACTIVE", "reason": "Kích hoạt thẳng bị chặn"},
        ).status_code
        == 409
    )
    with client.db_factory() as db:
        from app.model.entities import utcnow
        from app.model.operations import VerificationDocument

        partner = db.get(User, user_id)
        partner.phone_verified_at = partner.phone_verified_at or utcnow()
        for doc_type in ("CCCD_FRONT", "CCCD_BACK", "DRIVER_LICENSE"):
            db.add(
                VerificationDocument(
                    user_id=user_id,
                    doc_type=doc_type,
                    file_path=f"/static/kyc/{doc_type.lower()}.png",
                    mime_type="image/png",
                    size_bytes=1024,
                    digest=f"digest-{user_id}-{doc_type}",
                    review_status="PENDING",
                )
            )
        db.commit()
    approved = client.post(
        A + f"/verifications/{user_id}/approve",
        json={"note": "Đã kiểm tra hồ sơ"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["is_verified"]
    go_online(client, user_id)
    as_user(client, 1)
    assert client.patch(A + f"/users/{user_id}/status", json={"status": "SUSPENDED", "reason": "Vi phạm điều khoản"}).status_code == 200
    with client.db_factory() as db:
        assert not db.get(Driver, driver_id).is_online
    as_user(client, user_id)
    assert client.post(D + "/location", json=GPS).status_code == 403
    as_user(client, 1)
    assert client.patch(A + f"/users/{user_id}/status", json={"status": "ACTIVE", "reason": "Mở khóa sau kiểm tra"}).status_code == 200
    assert client.get(A + "/users?role=merchant").json()["total"] == 1
    assert client.get(A + "/users?role=invalid").status_code == 422
    assert client.patch(A + "/users/1/status", json={"status": "SUSPENDED", "reason": "Không cho phép"}).status_code == 409
    assert client.patch(A + "/users/99999/status", json={"status": "ACTIVE", "reason": "Không tồn tại"}).status_code == 404
    logs = client.get(A + "/audit-logs?action=USER_STATUS_CHANGED").json()
    assert logs["total"] == 2
    assert any(item["before"]["status"] == "ACTIVE" for item in logs["items"])


def test_suspend_merchant_hides_catalog(client):
    as_user(client, 1)
    response = client.patch(A + "/users/2/status", json={"status": "SUSPENDED", "reason": "Quán vi phạm"})
    assert response.status_code == 200, response.text
    as_user(client, 4)
    assert client.get(C + "/dishes/recommended").json()["items"] == []
    assert client.get(C + "/restaurants/1/menu").status_code == 404


def test_admin_cancellation_refunds_paid_order_exactly_once(client):
    order_id = new_order(client, prepaid=True)
    with client.db_factory() as db:
        before_balance = db.scalar(select(Wallet).where(Wallet.user_id == 4)).balance
    as_user(client, 1)
    response = client.post(A + f"/orders/{order_id}/cancel", json={"reason": "Quán gặp sự cố"})
    assert response.status_code == 200, response.text
    assert response.json()["refund_amount"] == 67000
    assert response.json()["refund_destination"] == "CUSTOMER_WALLET"
    assert client.post(A + f"/orders/{order_id}/cancel", json={"reason": "Gửi lại request"}).json()["idempotent"]
    with client.db_factory() as db:
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == 4))
        assert wallet.balance == before_balance + 67000
        assert db.scalar(select(func.count()).select_from(WalletTransaction).where(WalletTransaction.order_id == order_id, WalletTransaction.tx_type == WalletTxType.REFUND)) == 1
        assert db.get(Order, order_id).payment_status == PaymentStatus.REFUNDED
        assert db.get(Order, order_id).delivery.status == DeliveryStatus.FAILED
    as_user(client, 4)
    assert client.get(C + f"/orders/{order_id}").json()["status"] == "CANCELLED"


def test_cancel_unpaid_cod_releases_reserve_and_no_customer_credit(client):
    order_id = new_order(client)
    user_id, _ = new_driver(client)
    go_online(client, user_id)
    accept(client, order_id)
    with client.db_factory() as db:
        assert db.scalar(select(Wallet).where(Wallet.user_id == user_id)).locked_balance == 53500
    as_user(client, 1)
    response = client.post(A + f"/orders/{order_id}/cancel", json={"reason": "Tài xế gặp sự cố"})
    assert response.status_code == 200, response.text
    assert response.json()["refund_amount"] == 0
    with client.db_factory() as db:
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == user_id))
        assert wallet.balance == 1000000 and wallet.locked_balance == 0
        assert db.scalar(select(func.count()).select_from(WalletTransaction).where(WalletTransaction.order_id == order_id)) == 0
    as_user(client, user_id)
    assert client.get(D + "/orders/current").json()["trip"] is None
    assert client.post(D + f"/orders/{order_id}/complete", json={"cod_collected": True}).status_code == 409


def test_cannot_cancel_completed_or_refund_inconsistent_payment(client):
    as_user(client, 1)
    assert client.post(A + "/orders/1/cancel", json={"reason": "Đơn đã hoàn tất"}).status_code == 409
    order_id = new_order(client, prepaid=True)
    with client.db_factory() as db:
        db.get(Order, order_id).payments[0].amount = 9999999
        db.commit()
    as_user(client, 1)
    assert client.post(A + f"/orders/{order_id}/cancel", json={"reason": "Đối soát sai lệch"}).status_code == 409
    with client.db_factory() as db:
        assert db.get(Order, order_id).status == OrderStatus.READY_FOR_PICKUP
        assert db.scalar(select(func.count()).select_from(WalletTransaction).where(WalletTransaction.order_id == order_id)) == 0


def test_incidents_map_reports_and_filters(client):
    order_id = new_order(client)
    user_id, driver_id = new_driver(client)
    go_online(client, user_id)
    with client.db_factory() as db:
        # Disable timestamp trigger only in this test's isolated schema, then create a historical unassigned order.
        db.execute(__import__('sqlalchemy').text('ALTER TABLE orders DISABLE TRIGGER USER'))
        order = db.get(Order, order_id)
        order.created_at = order.updated_at = utcnow() - timedelta(hours=2)
        db.commit()
    as_user(client, 1)
    incidents = client.get(A + "/orders/incidents?kind=UNASSIGNED").json()
    assert order_id in [i["order_id"] for i in incidents["items"]]
    incidents = client.get(A + "/orders/incidents?kind=DELAYED").json()
    assert order_id in [i["order_id"] for i in incidents["items"]]
    map_view = client.get(A + "/dispatch/map").json()
    selected = next(d for d in map_view["drivers"] if d["id"] == driver_id)
    assert selected["longitude"] == GPS["longitude"] and selected["gps_is_fresh"]
    assert map_view["hotspots"][0]["active_orders"] >= 1
    report = client.get(A + "/reports/overview?from_date=2000-01-01&to_date=2100-01-01")
    assert report.status_code == 422
    assert client.get(A + "/reports/overview?from_date=2026-10-10&to_date=2026-10-01").status_code == 422
    assert client.get(A + "/reports/overview").status_code == 200
    assert client.get(A + "/users?page_size=101").status_code == 422


def test_fee_changes_affect_new_quotes_and_preserve_existing_orders(client):
    order_id = new_order(client)
    as_user(client, 1)
    payload = fees_payload(client)
    changed = {**payload, "base_fee": 25000, "per_km_fee": 8000, "restaurant_commission_rate": 0.2, "driver_commission_rate": 0.2}
    response = client.put(A + "/settings/fees", json=changed)
    assert response.status_code == 200, response.text
    assert response.json()["version"] == payload["version"] + 1
    assert client.put(A + "/settings/fees", json=changed).status_code == 409
    assert client.get(A + "/audit-logs?action=FEE_SETTINGS_CHANGED").json()["total"] == 1
    as_user(client, 4)
    assert client.get(C + f"/orders/{order_id}").json()["delivery_fee"] == 15000
    assert client.post(C + "/cart/items", json=ITEM).status_code == 201
    assert client.get(C + "/cart").json()["estimated_delivery_fee"] == 25000
    new = client.post(C + "/orders", json={"delivery_address": ADDRESS, "payment_method": "COD"})
    assert new.status_code == 201, new.text
    with client.db_factory() as db:
        created_order = db.get(Order, new.json()["id"])
        assert created_order.driver_commission_rate == Decimal("0.2")
        assert created_order.restaurant_commission_rate == Decimal("0.2")
        assert created_order.delivery.driver_net_earning == 20000
        old = db.get(Order, order_id)
        assert old.driver_commission_rate == Decimal("0.1")


@pytest.mark.parametrize("change", [{"base_fee": -1}, {"driver_commission_rate": 1.1}, {"restaurant_commission_rate": -0.1},
                                    {"night_start_hour": 24}, {"base_distance_km": 0}, {"per_km_fee": "NaN"}, {"version": 0}])
def test_fee_validation(client, change):
    as_user(client, 1)
    payload = fees_payload(client)
    assert client.put(A + "/settings/fees", json={**payload, **change}).status_code == 422


def test_night_shipping_rounding(client):
    with client.db_factory() as db:
        config = db.get(FeeSettings, 1)
        config.night_surcharge = Decimal("7000")
        # 16:00 UTC is 23:00 in Vietnam; 2.1km rounds one additional km.
        night = datetime(2026, 11, 15, 16, tzinfo=timezone.utc)
        day = datetime(2026, 11, 15, 5, tzinfo=timezone.utc)
        assert shipping_fee(config, 2.1, now=night) == 27000
        assert shipping_fee(config, 2, now=day) == 15000
        assert shipping_fee(config, 3, now=day) == 20000


def test_other_driver_cannot_change_or_complete_trip(client):
    order_id = new_order(client)
    owner, _ = new_driver(client)
    go_online(client, owner)
    accept(client, order_id)
    other, _ = new_driver(client)
    go_online(client, other)
    assert client.get(D + "/orders/current").json()["trip"] is None
    assert client.patch(D + f"/orders/{order_id}/step", json={"step": "ARRIVED_AT_STORE"}).status_code == 404
    assert client.post(D + f"/orders/{order_id}/complete", json={"cod_collected": True}).status_code == 404
    with client.db_factory() as db:
        assert db.get(Order, order_id).status == OrderStatus.READY_FOR_PICKUP


def test_driver_offline_does_not_drop_current_trip(client):
    order_id = new_order(client)
    user_id, _ = new_driver(client)
    go_online(client, user_id)
    accept(client, order_id)
    response = client.patch(D + "/status", json={"is_online": False})
    assert response.status_code == 200 and not response.json()["driver"]["is_online"]
    assert client.get(D + "/orders/current").json()["trip"]["order_id"] == order_id
    assert client.patch(D + "/status", json={"is_online": "true"}).status_code == 422


def test_financial_postings_and_order_transition_roll_back_together(client):
    from sqlalchemy import event
    from sqlalchemy.orm import Session
    order_id = new_order(client)
    user_id, _ = new_driver(client)
    go_online(client, user_id)
    accept(client, order_id)
    pickup(client, order_id)
    def fail_audit(session, *_):
        if any(isinstance(obj, AuditLog) and obj.action == "DELIVERY_COMPLETED" for obj in session.new):
            raise RuntimeError("test settlement failure")
    event.listen(Session, "before_flush", fail_audit)
    try:
        with pytest.raises(RuntimeError, match="test settlement failure"):
            client.post(D + f"/orders/{order_id}/complete", json={"cod_collected": True})
    finally:
        event.remove(Session, "before_flush", fail_audit)
    with client.db_factory() as db:
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == user_id))
        assert wallet.balance == 1000000 and wallet.locked_balance == 53500
        assert db.get(Order, order_id).status == OrderStatus.DELIVERING
        assert db.get(Order, order_id).payment_status == PaymentStatus.UNPAID
        assert db.scalar(select(func.count()).select_from(WalletTransaction).where(WalletTransaction.order_id == order_id)) == 0


def test_report_recognizes_completed_gmv_and_snapshotted_commission(client):
    as_user(client, 1)
    before = client.get(A + "/reports/overview").json()
    order_id = new_order(client)
    user_id, _ = new_driver(client)
    go_online(client, user_id)
    accept(client, order_id)
    pickup(client, order_id)
    assert client.post(D + f"/orders/{order_id}/complete", json={"cod_collected": True}).status_code == 200
    as_user(client, 1)
    after = client.get(A + "/reports/overview").json()
    assert after["completed_orders"] == before["completed_orders"] + 1
    assert after["gmv"] == before["gmv"] + 52000
    assert after["platform_fee_revenue"] == before["platform_fee_revenue"] + 9300


def test_operations_migration_is_reentrant_and_keeps_fee_changes(engine):
    from migrations.run_migration import execute_sql_file, MIGRATION_DIR
    with engine.begin() as db:
        db.execute(__import__('sqlalchemy').text('UPDATE platform_fee_settings SET version=7, base_fee=18000 WHERE id=1'))
    try:
        assert execute_sql_file(engine, MIGRATION_DIR / "006_driver_admin_api.sql")
        with engine.connect() as db:
            assert db.execute(select(FeeSettings.version, FeeSettings.base_fee)).one() == (7, Decimal("18000.00"))
    finally:
        with engine.begin() as db:
            db.execute(__import__('sqlalchemy').text('UPDATE platform_fee_settings SET version=1, base_fee=15000 WHERE id=1'))


def test_driver_cannot_accept_after_moving_outside_pickup_radius(client):
    order_id = new_order(client)
    user_id, _ = new_driver(client)
    go_online(client, user_id)
    assert client.post(D + "/location", json={"latitude": 0, "longitude": 0}).status_code == 200
    assert client.post(D + f"/orders/{order_id}/response", json={"action": "ACCEPT"}).status_code == 409


def test_local_delivery_demo_produces_real_offer_without_clearing_cart(client, monkeypatch):
    import scripts.create_delivery_demo as demo
    monkeypatch.setattr(demo, "SessionLocal", client.db_factory)
    as_user(client, 4)
    assert client.post(C + "/cart/items", json=ITEM).status_code == 201
    data = demo.create_demo()
    as_user(client, data["driver_user_id"])
    go_online(client, data["driver_user_id"])
    current = client.get(D + "/orders/current").json()
    assert data["order_id"] in [offer["order_id"] for offer in current["offers"]]
    assert current["driver"]["wallet_balance"] == 500000
    as_user(client, 4)
    assert len(client.get(C + "/cart").json()["items"]) == 1
