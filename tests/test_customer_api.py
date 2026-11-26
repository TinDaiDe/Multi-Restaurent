import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from starlette.websockets import WebSocketDisconnect

from app.model.customer import CartItem, Voucher
from app.model.entities import (
    Driver,
    FoodItem,
    Order,
    OrderStatus,
    Payment,
    Restaurant,
    User,
    UserRole,
    UserStatus,
)
from app.services.auth import issue_token, token_user_id

P = "/api/v1/customer"
ITEM = {
    "dish_id": 1,
    "quantity": 2,
    "selected_toppings": [
        {"group": "Khẩu phần", "option": "Lớn"},
        {"group": "Topping thêm", "option": "Trứng ốp la"},
    ],
    "note": "Ít cay",
}
ADDRESS = {
    "address": "124 Nguyễn Thị Minh Khai, Quận 3",
    "latitude": 10.778921,
    "longitude": 106.691405,
}
CHECKOUT = {
    "delivery_address": ADDRESS,
    "payment_method": "COD",
    "voucher_code": "DEMO10",
}


def add_item(client):
    response = client.post(P + "/cart/items", json=ITEM)
    assert response.status_code == 201, response.text
    return response.json()["item_id"]


def another_customer(client):
    with client.db_factory() as db:
        user = User(
            full_name="Other customer",
            email="other@example.com",
            phone="0905555555",
            password_hash="not-used",
            role=UserRole.CUSTOMER,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        db.commit()
        return user.id


def test_catalog_and_recommendations(client):
    client.headers.pop("Authorization")
    for suffix in ("/dishes/recommended", "/restaurants/featured"):
        response = client.get(P + suffix)
        assert response.status_code == 200, response.text
        assert response.json()["items"]
        near = client.get(
            P + suffix,
            params={"latitude": ADDRESS["latitude"], "longitude": ADDRESS["longitude"]},
        )
        assert near.status_code == 200, near.text
        assert near.json()["items"]
        far = client.get(P + suffix, params={"latitude": 0, "longitude": 0})
        assert far.status_code == 200, far.text
        assert far.json()["items"] == []
    recommended = client.get(P + "/dishes/recommended").json()["items"]
    assert 3 not in [d["id"] for d in recommended]  # unavailable
    detail = client.get(P + "/dishes/1").json()
    assert detail["price"] == 52000
    assert detail["options_schema"]["groups"][0]["required"] is True
    menu = client.get(P + "/restaurants/1/menu").json()
    assert len(menu["categories"]) == 2
    assert len(menu["categories"][0]["dishes"]) == 3  # includes sold-out item
    assert client.get(P + "/dishes/99999").status_code == 404
    assert client.get(P + "/restaurants/99999/menu").status_code == 404
    assert client.get(P + "/dishes/recommended?latitude=10").status_code == 422
    assert client.get(P + "/restaurants/featured?limit=101").status_code == 422


def test_cart_crud_reprices_and_requires_options(client):
    assert client.get(P + "/cart").json()["items"] == []
    assert (
        client.post(P + "/cart/items", json={"dish_id": 1, "quantity": 1}).status_code
        == 422
    )
    item_id = add_item(client)
    cart = client.get(P + "/cart").json()
    assert cart["subtotal"] == 154000  # (52000 + 15000 + 10000) * 2
    updated = client.put(
        P + f"/cart/items/{item_id}", json={"quantity": 1, "note": "Để riêng sốt"}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["subtotal"] == 77000
    assert updated.json()["items"][0]["note"] == "Để riêng sốt"
    updated = client.put(
        P + f"/cart/items/{item_id}",
        json={"selected_toppings": [{"group": "Khẩu phần", "option": "Vừa"}]},
    )
    assert updated.json()["subtotal"] == 52000
    with client.db_factory() as db:
        db.get(FoodItem, 1).discount_price = Decimal("50000")
        db.commit()
    assert client.get(P + "/cart").json()["subtotal"] == 50000
    assert client.delete(P + f"/cart/items/{item_id}").json()["items"] == []
    assert client.delete(P + f"/cart/items/{item_id}").status_code == 404
    add_item(client)
    assert client.delete(P + "/cart").json()["items"] == []
    assert client.delete(P + "/cart").json()["estimated_total"] == 0


@pytest.mark.parametrize(
    "change",
    [
        {"quantity": 0},
        {"quantity": -1},
        {"quantity": 100},
        {"quantity": 1.5},
        {"quantity": True},
        {"dish_id": 3},
        {"unit_price": 1},
        {"selected_toppings": [{"group": "Khẩu phần", "option": "Fake"}]},
        {"selected_toppings": [{"group": "Khẩu phần", "option": "Vừa"}] * 2},
        {"selected_toppings": [{"group": "Fake", "option": "Vừa"}]},
    ],
)
def test_cart_rejects_invalid_input(client, change):
    response = client.post(P + "/cart/items", json={**ITEM, **change})
    assert response.status_code in (409, 422), response.text
    assert client.get(P + "/cart").json()["items"] == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"quantity": None},
        {"note": None},
        {"quantity": 0},
        {"selected_toppings": []},
    ],
)
def test_invalid_cart_update_preserves_item(client, payload):
    item_id = add_item(client)
    assert client.put(P + f"/cart/items/{item_id}", json=payload).status_code == 422
    assert client.get(P + "/cart").json()["subtotal"] == 154000


def test_cannot_mix_restaurants(client):
    add_item(client)
    with client.db_factory() as db:
        owner = User(
            full_name="Owner two",
            email="owner2@example.com",
            phone="0908888888",
            password_hash="-",
            role=UserRole.RESTAURANT_MANAGER,
        )
        db.add(owner)
        db.flush()
        restaurant = Restaurant(
            owner_id=owner.id,
            name="Quán hai",
            slug="quan-hai",
            phone="0908888888",
            address="Quận 3",
            latitude=10.78,
            longitude=106.69,
        )
        db.add(restaurant)
        db.flush()
        from app.model.entities import Menu

        menu = Menu(restaurant_id=restaurant.id, name="Menu")
        db.add(menu)
        db.flush()
        dish = FoodItem(
            restaurant_id=restaurant.id,
            menu_id=menu.id,
            name="Món mới",
            base_price=10000,
        )
        db.add(dish)
        db.commit()
        dish_id = dish.id
    assert client.post(P + "/cart/items", json={"dish_id": dish_id}).status_code == 409
    client.delete(P + "/cart")
    assert client.post(P + "/cart/items", json={"dish_id": dish_id}).status_code == 201


def test_checkout_is_persistent_and_snapshot(client):
    add_item(client)
    response = client.post(P + "/orders", json=CHECKOUT)
    assert response.status_code == 201, response.text
    order = response.json()
    assert order["status"] == "PENDING"
    assert order["payment_status"] == "UNPAID"
    assert order["subtotal"] == 154000
    assert order["discount_amount"] == 15400
    assert order["total_amount"] == 153600
    assert order["items"][0]["selected_toppings"][1]["price"] == 10000
    assert client.get(P + "/cart").json()["items"] == []
    assert client.post(P + "/orders", json=CHECKOUT).status_code == 409
    with client.db_factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Payment)
                .where(Payment.order_id == order["id"])
            )
            == 1
        )
        assert db.get(Voucher, "DEMO10").used_count == 1
        db.get(FoodItem, 1).base_price = 999999
        db.get(FoodItem, 1).discount_price = 999999
        db.commit()
    detail = client.get(P + f"/orders/{order['id']}").json()
    assert detail["items"][0]["unit_price"] == 52000
    assert detail["payments"][0]["amount"] == 153600
    history = client.get(P + "/orders?status=PENDING&page_size=1").json()
    assert history["total"] >= 1 and len(history["items"]) == 1
    assert history["items"][0]["id"] == order["id"]
    assert client.get(P + "/orders?status=INVALID").status_code == 422
    assert client.get(P + "/orders?page=0").status_code == 422
    assert client.get(P + "/orders?status=DELIVERED").json()["total"] == 1


@pytest.mark.parametrize(
    "change,code",
    [
        ({"payment_method": "MOMO"}, 501),
        ({"payment_method": "VNPAY"}, 501),
        ({"voucher_code": "INVALID"}, 422),
        (
            {
                "delivery_address": {
                    "address": "Far away address",
                    "latitude": 0,
                    "longitude": 0,
                }
            },
            422,
        ),
        ({"delivery_address": "Địa chỉ chưa lưu"}, 422),
    ],
)
def test_checkout_errors_preserve_cart(client, change, code):
    add_item(client)
    before = client.get(P + "/orders").json()["total"]
    response = client.post(P + "/orders", json={**CHECKOUT, **change})
    assert response.status_code == code, response.text
    assert len(client.get(P + "/cart").json()["items"]) == 1
    assert client.get(P + "/orders").json()["total"] == before


def test_unavailable_after_add_blocks_checkout_but_cart_is_visible(client):
    add_item(client)
    with client.db_factory() as db:
        db.get(FoodItem, 1).is_available = False
        db.commit()
    cart = client.get(P + "/cart").json()
    assert cart["items"][0]["issues"] and not cart["can_checkout"]
    assert client.post(P + "/orders", json=CHECKOUT).status_code == 409
    assert len(client.get(P + "/cart").json()["items"]) == 1


@pytest.mark.parametrize("expired,exhausted", [(True, False), (False, True)])
def test_voucher_limits(client, expired, exhausted):
    add_item(client)
    with client.db_factory() as db:
        voucher = db.get(Voucher, "DEMO10")
        if expired:
            voucher.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        if exhausted:
            voucher.used_count = voucher.usage_limit
        db.commit()
    assert client.post(P + "/orders", json=CHECKOUT).status_code == 422
    assert len(client.get(P + "/cart").json()["items"]) == 1


def test_ownership_and_role_checks(client):
    item_id = add_item(client)
    other = another_customer(client)
    client.headers["Authorization"] = "Bearer " + issue_token(other)
    assert client.get(P + "/cart").json()["items"] == []
    assert (
        client.put(P + f"/cart/items/{item_id}", json={"quantity": 1}).status_code
        == 404
    )
    assert client.delete(P + f"/cart/items/{item_id}").status_code == 404
    assert client.get(P + "/orders/1").status_code == 404
    assert client.get(P + "/orders/1/tracking").status_code == 404
    assert client.get(P + "/orders").json()["total"] == 0
    client.delete(P + "/cart")
    client.headers["Authorization"] = "Bearer " + issue_token(4)
    assert len(client.get(P + "/cart").json()["items"]) == 1
    client.headers["Authorization"] = "Bearer " + issue_token(
        1
    )  # admin is not customer
    assert client.get(P + "/profile").status_code == 403
    client.headers.pop("Authorization")
    assert client.get(P + "/profile").status_code == 401
    client.headers["Authorization"] = "Bearer invalid-token"
    assert client.get(P + "/cart").status_code == 401


def test_profile_and_saved_address(client):
    profile = client.get(P + "/profile").json()
    assert "password_hash" not in profile
    saved = {**ADDRESS, "label": "Nhà", "is_default": True}
    response = client.put(
        P + "/profile",
        json={"full_name": "Tín", "phone": "0907777777", "addresses": [saved]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["addresses"][0]["id"]
    assert response.json()["full_name"] == "Tín"
    assert client.put(P + "/profile", json={"phone": "0900000001"}).status_code == 409
    assert (
        client.put(P + "/profile", json={"email": "change@example.com"}).status_code
        == 422
    )
    assert (
        client.put(P + "/profile", json={"addresses": [saved, saved]}).status_code
        == 422
    )
    assert (
        client.put(
            P + "/profile", json={"avatar_url": "javascript:alert(1)"}
        ).status_code
        == 422
    )
    assert client.put(P + "/profile", json={"full_name": None}).status_code == 422
    add_item(client)
    response = client.post(
        P + "/orders", json={**CHECKOUT, "delivery_address": ADDRESS["address"]}
    )
    assert response.status_code == 201, response.text
    assert (
        client.put(
            P + "/profile", json={"addresses": [], "avatar_url": None}
        ).status_code
        == 200
    )


def test_tracking_matches_database_and_hides_completed_gps(client):
    # Tracking an assigned order is an explicit test precondition; fresh demo drivers start idle.
    from app.model.entities import Delivery, DeliveryStatus

    with client.db_factory() as db:
        order = db.get(Order, 3)
        order.driver_id = 1
        delivery = db.scalar(select(Delivery).where(Delivery.order_id == 3))
        delivery.driver_id = 1
        delivery.status = DeliveryStatus.ASSIGNED
        delivery.assigned_at = datetime.now(timezone.utc)
        db.commit()
    active = client.get(P + "/orders/3/tracking").json()
    assert active["status"] == "COOKING" and active["location_available"]
    assert client.get(P + "/orders/1/tracking").json()["driver"]["latitude"] is None
    with client.websocket_connect("/ws/orders/3/tracking") as ws:
        ws.send_json({"token": issue_token(4)})
        first = ws.receive_json()
        assert first["event"] == "TRACKING_UPDATED"
        assert first["driver"]["latitude"] == active["driver"]["latitude"]
        with client.db_factory() as db:
            db.get(Driver, 1).current_latitude = Decimal("10.7800000")
            db.get(Order, 3).status = OrderStatus.DELIVERING
            db.commit()
        second = ws.receive_json()
        assert second["status"] == "DELIVERING"
        assert second["driver"]["latitude"] == 10.78
    with client.websocket_connect("/ws/orders/1/tracking") as ws:
        ws.send_json({"token": issue_token(4)})
        assert ws.receive_json()["is_terminal"]
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 1000


@pytest.mark.parametrize(
    "order_id,token_kind,close_code",
    [(1, "invalid", 4401), (1, "other", 4404), (99999, "valid", 4404)],
)
def test_tracking_socket_denies_wrong_user(client, order_id, token_kind, close_code):
    token = (
        "invalid"
        if token_kind == "invalid"
        else issue_token(another_customer(client) if token_kind == "other" else 4)
    )
    with client.websocket_connect(f"/ws/orders/{order_id}/tracking") as ws:
        ws.send_json({"token": token})
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == close_code


def test_expired_and_tampered_tokens(client, monkeypatch):
    from app.services import auth

    token = issue_token(4)
    assert token_user_id(token) == 4
    client.headers["Authorization"] = "Bearer " + token + "x"
    assert client.get(P + "/profile").status_code == 401
    monkeypatch.setattr(auth.time, "time", lambda: time.time_ns() / 1e9 + 4000)
    client.headers["Authorization"] = "Bearer " + token
    assert client.get(P + "/profile").status_code == 401


def test_existing_pages_and_merchant_startup(client):
    for url in (
        "/",
        "/restaurant/1",
        "/cart",
        "/checkout",
        "/tracking/1",
        "/order-history",
        "/profile",
        "/restaurant/orders",
    ):
        response = client.get(url)
        assert response.status_code == 200, (url, response.text[:200])
    response = client.patch(
        "/api/v1/merchant/orders/ORD-2026-089/status", json={"status": "ACCEPTED"}
    )
    assert response.status_code == 403, response.text


def test_checkout_rolls_back_on_payment_write_failure(client):
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    add_item(client)
    before = client.get(P + "/orders").json()["total"]

    def fail_payment(session, *_):
        if any(isinstance(obj, Payment) for obj in session.new):
            raise RuntimeError("test: simulated payment persistence failure")

    event.listen(Session, "before_flush", fail_payment)
    try:
        with pytest.raises(RuntimeError, match="payment persistence failure"):
            client.post(P + "/orders", json=CHECKOUT)
    finally:
        event.remove(Session, "before_flush", fail_payment)
    assert client.get(P + "/orders").json()["total"] == before
    assert len(client.get(P + "/cart").json()["items"]) == 1
    with client.db_factory() as db:
        assert db.get(Voucher, "DEMO10").used_count == 0


def test_parallel_checkout_creates_only_one_order(engine):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fastapi import HTTPException
    from sqlalchemy.orm import sessionmaker
    from app.schemas.customer import CreateOrder
    from app.services.auth import require_customer
    from app.services.customer import checkout

    factory = sessionmaker(bind=engine)
    with factory() as db:
        user = User(
            full_name="Parallel",
            email="parallel@example.com",
            phone="0906666666",
            password_hash="-",
            role=UserRole.CUSTOMER,
        )
        db.add(user)
        db.flush()
        user_id = user.id
        db.add(
            CartItem(
                customer_id=user_id,
                dish_id=1,
                quantity=1,
                selected_toppings=[{"group": "Khẩu phần", "option": "Vừa"}],
            )
        )
        db.commit()
    barrier = Barrier(2)

    def submit():
        with factory() as db:
            barrier.wait(timeout=10)
            user = require_customer(db, user_id, lock=True)
            try:
                order = checkout(
                    db,
                    user,
                    CreateOrder(delivery_address=ADDRESS, payment_method="COD"),
                )
                return order.id
            except HTTPException as exc:
                db.rollback()
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: submit(), range(2)))
    assert results.count(409) == 1
    with factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Order)
                .where(Order.customer_id == user_id)
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(CartItem)
                .where(CartItem.customer_id == user_id)
            )
            == 0
        )


def test_customer_migration_can_be_reapplied_without_losing_data(engine):
    from migrations.run_migration import execute_sql_file, MIGRATION_DIR

    with engine.connect() as db:
        before = db.scalar(select(func.count()).select_from(User))
    assert execute_sql_file(engine, MIGRATION_DIR / "004_customer_api.sql")
    with engine.connect() as db:
        assert db.scalar(select(func.count()).select_from(User)) == before
