"""P0/P1 security, token revocation, WebSocket auth, driver release/fail, and cart merge tests."""

from io import BytesIO
from uuid import uuid4

from PIL import Image
import pytest
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from app.model.entities import (
    DeliveryStatus,
    Driver,
    Order,
    User,
    UserRole,
    UserStatus,
    utcnow,
)
from app.services import auth
from app.services.auth import issue_token, issue_token_pair


def _png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, format="PNG")
    return buf.getvalue()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_refresh_token_replay_and_logout_db_revocation_and_change_password(client):
    suffix = uuid4().hex[:8]
    email = f"sec_{suffix}@example.com"
    phone = f"09{int(suffix, 16) % 100000000:08d}"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Security Tester",
            "email": email,
            "phone": phone,
            "password": "Password123!",
            "role": "customer",
        },
    )
    assert reg.status_code == 201, reg.text
    uid = reg.json()["user"]["id"]

    login = client.post(
        "/api/v1/auth/login",
        json={"username": email, "password": "Password123!"},
    )
    assert login.status_code == 200, login.text
    access_1 = login.json()["access_token"]
    refresh_1 = login.json()["refresh_token"]

    # 1. Refresh succeeds once, then replaying the same refresh_token returns 401.
    ref = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert ref.status_code == 200, ref.text
    access_2 = ref.json()["access_token"]
    refresh_2 = ref.json()["refresh_token"]

    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert replay.status_code == 401, replay.text

    # 2. Logout revokes tokens in DB; clearing _REVOKED_JTIS still rejects them (401).
    out = client.post(
        "/api/v1/auth/logout",
        headers=_auth_header(access_2),
        json={"refresh_token": refresh_2},
    )
    assert out.status_code == 200, out.text
    auth._REVOKED_JTIS.clear()

    assert (
        client.get("/api/v1/customer/profile", headers=_auth_header(access_2)).status_code
        == 401
    )
    assert (
        client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2}).status_code
        == 401
    )

    # 3. change-password increments session_version and invalidates prior access tokens.
    login_2 = client.post(
        "/api/v1/auth/login",
        json={"username": email, "password": "Password123!"},
    )
    assert login_2.status_code == 200, login_2.text
    old_access = login_2.json()["access_token"]

    cp = client.post(
        "/api/v1/auth/change-password",
        headers=_auth_header(old_access),
        json={
            "current_password": "Password123!",
            "new_password": "NewPassword456!",
            "confirm_password": "NewPassword456!",
        },
    )
    assert cp.status_code == 200, cp.text
    new_access = cp.json()["access_token"]
    assert new_access and new_access != old_access

    with client.db_factory() as db:
        assert db.get(User, uid).session_version == 1

    assert (
        client.get("/api/v1/customer/profile", headers=_auth_header(old_access)).status_code
        == 401
    )
    assert (
        client.get("/api/v1/customer/profile", headers=_auth_header(new_access)).status_code
        == 200
    )


def test_websockets_reject_revoked_and_stale_session_version(client):
    # Create an order for customer 4 so /ws/orders/{id}/tracking has a valid target.
    add = client.post(
        "/api/v1/customer/cart/items",
        headers=_auth_header(issue_token(4)),
        json={
            "dish_id": 1,
            "quantity": 1,
            "selected_toppings": [{"group": "Khẩu phần", "option": "Lớn"}],
        },
    )
    assert add.status_code == 201, add.text
    order_res = client.post(
        "/api/v1/customer/orders",
        headers=_auth_header(issue_token(4)),
        json={
            "delivery_address": {
                "address": "19 Nguyễn Hữu Thọ, Quận 7, TP.HCM",
                "latitude": 10.7322,
                "longitude": 106.6994,
            },
            "payment_method": "COD",
        },
    )
    assert order_res.status_code == 201, order_res.text
    order_id = order_res.json()["id"]

    ws_targets = [
        (1, "/ws/admin/dispatch-map"),
        (2, "/ws/restaurant/orders"),
        (3, "/ws/driver/live"),
        (4, f"/ws/orders/{order_id}/tracking"),
    ]

    for uid, ws_path in ws_targets:
        # Case A: logged-out token (even after clearing _REVOKED_JTIS)
        revoked_tok = issue_token(uid, session_version=0)
        out = client.post("/api/v1/auth/logout", headers=_auth_header(revoked_tok))
        assert out.status_code == 200, out.text
        auth._REVOKED_JTIS.clear()

        with client.websocket_connect(ws_path) as ws:
            ws.send_json({"token": revoked_tok})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_json()
            assert exc_info.value.code == 4401

        # Case B: stale session_version
        stale_tok = issue_token(uid, session_version=99)
        with client.websocket_connect(ws_path) as ws:
            ws.send_json({"token": stale_tok})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_json()
            assert exc_info.value.code == 4401


def test_driver_release_fail_and_merchant_cancel_blocked_after_arrived(client):
    # Ensure driver 3 is online, idle, and near restaurant 1 with enough wallet balance.
    with client.db_factory() as db:
        drv = db.scalar(select(Driver).where(Driver.user_id == 3))
        drv.is_online = True
        drv.is_busy = False
        drv.current_latitude = 10.778921
        drv.current_longitude = 106.691405
        drv.last_active_at = utcnow()
        db.commit()

    # Customer 4 creates an order.
    client.delete("/api/v1/customer/cart", headers=_auth_header(issue_token(4)))
    add = client.post(
        "/api/v1/customer/cart/items",
        headers=_auth_header(issue_token(4)),
        json={
            "dish_id": 1,
            "quantity": 1,
            "selected_toppings": [{"group": "Khẩu phần", "option": "Lớn"}],
        },
    )
    assert add.status_code == 201, add.text
    order_res = client.post(
        "/api/v1/customer/orders",
        headers=_auth_header(issue_token(4)),
        json={
            "delivery_address": {
                "address": "123 Lê Lợi, Quận 1, TP.HCM",
                "latitude": 10.7731,
                "longitude": 106.7012,
            },
            "payment_method": "COD",
        },
    )
    assert order_res.status_code == 201, order_res.text
    order_id = order_res.json()["id"]

    # Merchant 2 prepares and marks READY_FOR_PICKUP.
    m_hdr = _auth_header(issue_token(2))
    assert (
        client.patch(
            f"/api/v1/merchant/orders/{order_id}/status",
            headers=m_hdr,
            json={"status": "CONFIRMED"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/merchant/orders/{order_id}/status",
            headers=m_hdr,
            json={"status": "PREPARING"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/merchant/orders/{order_id}/status",
            headers=m_hdr,
            json={"status": "READY_FOR_PICKUP"},
        ).status_code
        == 200
    )

    # Driver 3 accepts, then releases -> BROADCASTING & is_busy=False.
    d_hdr = _auth_header(issue_token(3))
    acc = client.post(
        f"/api/v1/driver/orders/{order_id}/response",
        headers=d_hdr,
        json={"action": "ACCEPT"},
    )
    assert acc.status_code == 200, acc.text

    rel = client.post(
        f"/api/v1/driver/orders/{order_id}/release",
        headers=d_hdr,
        json={"reason": "Xe hỏng lốp giữa đường"},
    )
    assert rel.status_code == 200, rel.text
    with client.db_factory() as db:
        order = db.get(Order, order_id)
        drv = db.scalar(select(Driver).where(Driver.user_id == 3))
        assert order.driver_id is None
        assert order.delivery.status == DeliveryStatus.BROADCASTING
        assert drv.is_busy is False

    # Re-dispatch and accept again, then ARRIVED_AT_STORE.
    assert (
        client.post(
            f"/api/v1/admin/orders/{order_id}/redispatch",
            headers=_auth_header(issue_token(1)),
            json={"radius_km": 5, "bonus": 0, "reason": "Điều phối lại sau nhả cuốc"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/driver/orders/{order_id}/response",
            headers=d_hdr,
            json={"action": "ACCEPT"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/driver/orders/{order_id}/step",
            headers=d_hdr,
            json={"step": "ARRIVED_AT_STORE"},
        ).status_code
        == 200
    )

    # Merchant cannot cancel after driver ARRIVED_AT_STORE (409).
    blocked_cancel = client.patch(
        f"/api/v1/merchant/orders/{order_id}/status",
        headers=m_hdr,
        json={"status": "CANCELLED", "reason": "Quán đóng cửa đột xuất"},
    )
    assert blocked_cancel.status_code == 409, blocked_cancel.text

    # Driver picks up, then fails trip with proof image.
    assert (
        client.patch(
            f"/api/v1/driver/orders/{order_id}/step",
            headers=d_hdr,
            json={"step": "PICKED_UP"},
        ).status_code
        == 200
    )
    failed = client.post(
        f"/api/v1/driver/orders/{order_id}/fail",
        headers=d_hdr,
        data={"reason": "Khách không nghe máy nhiều lần"},
        files={"proof": ("fail.png", _png_bytes(), "image/png")},
    )
    assert failed.status_code == 200, failed.text
    with client.db_factory() as db:
        order = db.get(Order, order_id)
        drv = db.scalar(select(Driver).where(Driver.user_id == 3))
        assert order.delivery.status == DeliveryStatus.FAILED
        assert order.delivery.proof_image_url
        assert drv.is_busy is False


def test_cart_merges_duplicate_items(client):
    c_hdr = _auth_header(issue_token(4))
    client.delete("/api/v1/customer/cart", headers=c_hdr)

    payload = {
        "dish_id": 1,
        "quantity": 2,
        "selected_toppings": [{"group": "Khẩu phần", "option": "Lớn"}],
        "note": "Ít hành",
    }
    r1 = client.post("/api/v1/customer/cart/items", headers=c_hdr, json=payload)
    assert r1.status_code == 201, r1.text

    r2 = client.post(
        "/api/v1/customer/cart/items",
        headers=c_hdr,
        json={**payload, "quantity": 3},
    )
    assert r2.status_code == 201, r2.text
    cart = client.get("/api/v1/customer/cart", headers=c_hdr)
    assert cart.status_code == 200, cart.text
    items = cart.json()["items"]
    assert len(items) == 1
    assert items[0]["quantity"] == 5

    # Exceeding 99 when merging should be rejected (422).
    r3 = client.post(
        "/api/v1/customer/cart/items",
        headers=c_hdr,
        json={**payload, "quantity": 95},
    )
    assert r3.status_code in (400, 422), r3.text
