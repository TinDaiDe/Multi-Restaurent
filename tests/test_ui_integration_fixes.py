"""Regression tests for UI contracts and the security/financial boundaries behind controls."""

from datetime import timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select
from fastapi.testclient import TestClient
from app.model.entities import User, UserStatus, Order, Wallet, Driver, utcnow
from app.model.customer import Voucher
from app.model.operations import PaymentIntent
from app.services.auth import issue_token
from tests.test_customer_api import add_item, CHECKOUT, P


def headers(uid):
    return {"Authorization": "Bearer " + issue_token(uid)}


def test_recommendations_do_not_duplicate_foods_or_mix_menu_categories(client):
    data = client.get(P + "/dishes/recommended?limit=100").json()
    ids = [item["id"] for item in data["items"]]
    assert len(ids) == len(set(ids)), "JOIN must use each food item's own menu_id"
    menu = client.get(P + "/restaurants/1/menu").json()
    for category in menu["categories"]:
        result = client.get(
            P + "/dishes/recommended",
            params={"category": category["name"], "limit": 100},
        ).json()
        expected = {dish["id"] for dish in category["dishes"] if dish["is_available"]}
        actual = {dish["id"] for dish in result["items"] if dish["restaurant_id"] == 1}
        assert actual == expected


def test_quote_is_read_only_and_checkout_keeps_recipient(client):
    add_item(client)
    with client.db_factory() as db:
        old_uses = db.get(Voucher, "DEMO10").used_count
    for _ in range(2):
        preview = client.post(P + "/checkout/quote", json=CHECKOUT)
        assert preview.status_code == 200, preview.text
        assert preview.json()["discount_amount"] == 15400
        assert preview.json()["total_amount"] == 153600
    with client.db_factory() as db:
        assert db.get(Voucher, "DEMO10").used_count == old_uses
    assert len(client.get(P + "/cart").json()["items"]) == 1
    r = client.post(
        P + "/orders",
        json={
            **CHECKOUT,
            "recipient_name": "Người nhận khác",
            "recipient_phone": "0919888777",
        },
    )
    assert r.status_code == 201, r.text
    detail = client.get(P + f"/orders/{r.json()['id']}").json()
    assert detail["recipient_name"] == "Người nhận khác"
    assert detail["recipient_phone"] == "0919888777"


def test_wallet_checkout_without_gateway_token_debits_once(client):
    add_item(client)
    with client.db_factory() as db:
        w = db.scalar(select(Wallet).where(Wallet.user_id == 4))
        before = w.balance
    first = client.post(P + "/orders", json={**CHECKOUT, "payment_method": "WALLET"})
    assert first.status_code == 201, first.text
    assert (
        client.post(
            P + "/orders", json={**CHECKOUT, "payment_method": "WALLET"}
        ).status_code
        == 409
    )
    with client.db_factory() as db:
        assert db.scalar(
            select(Wallet).where(Wallet.user_id == 4)
        ).balance == before - Decimal(str(first.json()["total_amount"]))


def test_sandbox_receipt_binds_amount_owner_method_and_single_use(client, monkeypatch):
    monkeypatch.setenv("ENABLE_SANDBOX_PAYMENTS", "true")
    add_item(client)
    total = client.post(P + "/checkout/quote", json=CHECKOUT).json()["total_amount"]
    bad = client.post(
        P + "/orders",
        json={
            **CHECKOUT,
            "payment_method": "MOMO",
            "payment_token": "forged-not-a-receipt",
        },
    )
    assert bad.status_code == 422 and len(client.get(P + "/cart").json()["items"]) == 1
    tok = client.post(
        "/api/v1/payments/sandbox/token",
        json={"payment_method": "MOMO", "amount": total},
    ).json()["payment_token"]
    assert (
        client.post(
            P + "/orders",
            json={**CHECKOUT, "payment_method": "VNPAY", "payment_token": tok},
        ).status_code
        == 422
    )
    order = client.post(
        P + "/orders", json={**CHECKOUT, "payment_method": "MOMO", "payment_token": tok}
    )
    assert order.status_code == 201, order.text
    add_item(client)
    assert (
        client.post(
            P + "/orders",
            json={**CHECKOUT, "payment_method": "MOMO", "payment_token": tok},
        ).status_code
        == 409
    )
    assert len(client.get(P + "/cart").json()["items"]) == 1


def test_merchant_api_has_no_anonymous_or_customer_fallback(client):
    client.headers.clear()
    for method, url, body in [
        ("GET", "/api/v1/merchant/orders", None),
        ("PUT", "/api/v1/merchant/profile", {"name": "Unauthorized change"}),
    ]:
        response = client.request(method, url, json=body)
        assert response.status_code == 401, response.text
    assert (
        client.patch(
            "/api/v1/merchant/orders/ORD-2026-089/status",
            headers=headers(4),
            json={"status": "ACCEPTED"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/restaurant/orders/ORD-2026-089/transition",
            json={"target_status": "PREPARING"},
        ).status_code
        == 404
    )


def test_admin_detail_permissions_and_actual_order_id(client):
    add_item(client)
    o = client.post(P + "/orders", json=CHECKOUT).json()
    url = f"/api/v1/admin/orders/{o['id']}"
    assert client.get(url).status_code == 403
    detail = client.get(url, headers=headers(1))
    assert detail.status_code == 200 and detail.json()["id"] == o["id"]
    assert detail.json()["items"]


def test_search_filter_sort_and_pagination(client):
    r = client.get(P + "/dishes/recommended?q=Cơm&sort=price&limit=1&page=1")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["page_size"] == 1 and len(data["items"]) <= 1
    assert data["categories"] and data["total"] >= len(data["items"])
    assert client.get(P + "/dishes/recommended?sort=unknown").status_code == 422


def test_invalid_menu_options_rejected_without_creating_dish(client):
    before = client.get("/api/v1/merchant/dishes", headers=headers(2)).json()["total"]
    invalid = [
        {"groups": "not-a-list"},
        {
            "groups": [
                {
                    "name": "Size",
                    "required": True,
                    "max_select": 3,
                    "options": [{"title": "L", "price": 0}],
                }
            ]
        },
        {
            "groups": [
                {"name": "Topping", "options": [{"title": "Egg", "price": -1000}]}
            ]
        },
    ]
    for options in invalid:
        r = client.post(
            "/api/v1/merchant/dishes",
            headers=headers(2),
            json={"name": "Invalid dish", "price": 50000, "options_schema": options},
        )
        assert r.status_code == 422, r.text
    assert (
        client.get("/api/v1/merchant/dishes", headers=headers(2)).json()["total"]
        == before
    )


def test_redispatch_assign_and_cod_reserve_are_idempotent(client):
    add_item(client)
    o = client.post(P + "/orders", json=CHECKOUT).json()
    oid = o["id"]
    assert (
        client.patch(
            f"/api/v1/merchant/orders/{oid}/status",
            headers=headers(2),
            json={"status": "PREPARING"},
        ).status_code
        == 200
    )
    with client.db_factory() as db:
        # Driver 1 owns a seeded active order; release only that fixture order for this test.
        from app.model.entities import OrderStatus

        for order in db.scalars(select(Order).where(Order.driver_id == 1)):
            order.status = OrderStatus.COMPLETED
        drv = db.get(Driver, 1)
        drv.is_online = True
        drv.is_busy = False
        drv.current_latitude = 10.778921
        drv.current_longitude = 106.691405
        drv.last_active_at = utcnow()
        w = db.scalar(select(Wallet).where(Wallet.user_id == drv.user_id))
        w.balance = 1000000
        w.locked_balance = 0
        w.is_locked_for_dispatch = False
        db.commit()
        driver_id = drv.id
    red = client.post(
        f"/api/v1/admin/orders/{oid}/redispatch",
        headers=headers(1),
        json={"radius_km": 8, "bonus": 15000, "reason": "Kiểm tra điều phối lại"},
    )
    assert red.status_code == 200, red.text
    eligible = client.get(
        f"/api/v1/admin/orders/{oid}/eligible-drivers", headers=headers(1)
    )
    assert any(
        i["driver_id"] == driver_id for i in eligible.json()["items"]
    ), eligible.text
    assign_url = f"/api/v1/admin/orders/{oid}/assign-driver"
    payload = {"driver_id": driver_id, "reason": "Gán thủ công qua admin"}
    one = client.post(assign_url, headers=headers(1), json=payload)
    assert one.status_code == 200, one.text
    assert one.json()["trip"]["net_earning"] == 28500
    with client.db_factory() as db:
        locked = db.scalar(select(Wallet).where(Wallet.user_id == 3)).locked_balance
    two = client.post(assign_url, headers=headers(1), json=payload)
    assert two.status_code == 200 and two.json()["idempotent"]
    with client.db_factory() as db:
        assert (
            db.scalar(select(Wallet).where(Wallet.user_id == 3)).locked_balance
            == locked
        )


def test_new_partner_requires_approval(client):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "New Driver",
            "email": "approval-regression@example.test",
            "phone": "0912456789",
            "password": "Password123!",
            "role": "driver",
        },
    )
    assert reg.status_code == 201 and reg.json()["user"]["status"] == "PENDING_APPROVAL"
    uid = reg.json()["user"]["id"]
    assert reg.json()["access_token"] is None and reg.json()["refresh_token"] is None
    assert (
        client.post(
            "/api/v1/auth/login",
            json={
                "username": "approval-regression@example.test",
                "password": "Password123!",
            },
        ).status_code
        == 403
    )
    blocked = client.patch(
        f"/api/v1/admin/users/{uid}/status",
        headers=headers(1),
        json={"status": "ACTIVE", "reason": "Kích hoạt thẳng bị chặn"},
    )
    assert blocked.status_code == 409, blocked.text
    with client.db_factory() as db:
        from app.model.entities import User, utcnow
        from app.model.operations import VerificationDocument

        partner = db.get(User, uid)
        partner.phone_verified_at = utcnow()
        for doc_type in ("CCCD_FRONT", "CCCD_BACK", "DRIVER_LICENSE"):
            db.add(
                VerificationDocument(
                    user_id=uid,
                    doc_type=doc_type,
                    file_path=f"/static/kyc/{doc_type.lower()}.png",
                    mime_type="image/png",
                    size_bytes=1024,
                    digest=f"digest-ui-{uid}-{doc_type}",
                    review_status="PENDING",
                )
            )
        db.commit()
    approved = client.post(
        f"/api/v1/admin/verifications/{uid}/approve",
        headers=headers(1),
        json={"note": "Duyệt hồ sơ hợp lệ"},
    )
    assert approved.status_code == 200, approved.text
    assert (
        client.patch(
            f"/api/v1/admin/users/{uid}/status",
            headers=headers(1),
            json={"status": "SUSPENDED", "reason": "Tạm khóa"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/admin/users/{uid}/status",
            headers=headers(1),
            json={"status": "ACTIVE", "reason": "Mở lại"},
        ).status_code
        == 200
    )
    login = client.post(
        "/api/v1/auth/login",
        json={
            "username": "approval-regression@example.test",
            "password": "Password123!",
        },
    )
    assert login.status_code == 200
    assert (
        client.get(
            "/api/v1/driver/orders/current",
            headers={"Authorization": "Bearer " + login.json()["access_token"]},
        ).status_code
        == 200
    )


def test_admin_role_change_creates_matching_profile_and_wallet(client):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Role Change",
            "email": "role-change@example.test",
            "phone": "0918456789",
            "password": "Password123!",
            "role": "customer",
        },
    ).json()
    uid = reg["user"]["id"]
    r = client.patch(
        f"/api/v1/admin/users/{uid}/role",
        headers=headers(1),
        json={"role": "DRIVER", "reason": "Chuyển sang tài xế mới"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "DRIVER" and r.json()["status"] == "PENDING_APPROVAL"
    with client.db_factory() as db:
        u = db.get(User, uid)
        assert u.driver_profile is not None
        assert u.wallet.owner_type.value == "DRIVER"
        assert u.wallet.min_required_balance == 100000
    assert (
        client.patch(
            "/api/v1/admin/users/1/role",
            headers=headers(1),
            json={"role": "DRIVER", "reason": "Không được đổi admin"},
        ).status_code
        == 409
    )
    assert (
        client.patch(
            "/api/v1/admin/users/4/role",
            headers=headers(1),
            json={"role": "DRIVER", "reason": "Không đổi tài khoản có tiền"},
        ).status_code
        == 409
    )


def test_wallet_withdraw_below_threshold_locks_cod_and_topup_unlocks(
    client, monkeypatch
):
    monkeypatch.setenv("ENABLE_SANDBOX_WALLET", "true")
    with client.db_factory() as db:
        w = db.scalar(select(Wallet).where(Wallet.user_id == 3))
        w.balance = 110000
        w.locked_balance = 0
        w.min_required_balance = 100000
        w.is_locked_for_dispatch = False
        db.commit()
    r = client.post(
        "/api/v1/wallet/withdraw", headers=headers(3), json={"amount": 20000}
    )
    assert r.status_code == 200 and r.json()["wallet"]["is_locked_for_dispatch"]
    r = client.post("/api/v1/wallet/topup", headers=headers(3), json={"amount": 20000})
    assert r.status_code == 200 and not r.json()["wallet"]["is_locked_for_dispatch"]


def test_merchant_websocket_rejects_customer_and_broadcasts_only_its_tenant(client):
    from starlette.websockets import WebSocketDisconnect

    with client.websocket_connect("/ws/restaurant/orders") as ws:
        ws.send_json({"token": issue_token(4)})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    from Routers.Restaurant import RestaurantConnectionManager
    import asyncio

    class Socket:
        def __init__(self):
            self.messages = []

        async def send_json(self, payload):
            self.messages.append(payload)

    async def check():
        manager = RestaurantConnectionManager()
        one, two = Socket(), Socket()
        await manager.connect(one, 1)
        await manager.connect(two, 2)
        await manager.broadcast(
            {"restaurant_id": 1, "event": "NEW_ORDER", "order_id": 100}
        )
        assert len(one.messages) == 1 and not two.messages

    asyncio.run(check())
