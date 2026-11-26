"""Verify the downloaded UI can be distinguished and assets cannot silently stay stale."""

from pathlib import Path
import re
from fastapi.testclient import TestClient
from sqlalchemy import text
from mainsever import app
from app.release import RELEASE, asset_url
from tests.test_customer_api import CHECKOUT


def test_every_actor_serves_hashed_assets_and_visible_release():
    with TestClient(app) as browser:
        for path in [
            "/",
            "/checkout",
            "/profile",
            "/restaurant/store-info",
            "/restaurant/orders",
            "/driver/delivery-active",
            "/admin/dashboard",
        ]:
            r = browser.get(path)
            assert r.status_code == 200, (path, r.text)
            assert r.headers["cache-control"] == "no-store"
            assert r.headers["x-labep-release"] == RELEASE
            assert f'data-app-release="{RELEASE}"' in r.text
            urls = re.findall(
                r'(?:src|href)="(/static/[^\"]+\.(?:js|css)[^\"]*)"', r.text
            )
            assert urls
            for url in urls:
                assert "?v=" in url, url
                asset = browser.get(url)
                assert asset.status_code == 200
                assert "must-revalidate" in asset.headers["cache-control"]
        assert "restaurantTab" not in browser.get(asset_url("js/customer-home.js")).text
        assert (
            "data-restaurant-details"
            in browser.get(asset_url("js/customer-layout.js")).text
        )


def test_full_seed_logins_and_order_appears_only_at_its_restaurant(client):
    sql = (
        Path(__file__).resolve().parents[1] / "migrations/008_seed_full_sample_data.sql"
    )
    with client.db_factory() as db:
        db.execute(text(sql.read_text()))
        db.commit()
    sessions = {}
    for email, rid in [
        ("partner@bepnha.vn", 1),
        ("partner2@greenbowl.vn", 2),
        ("partner3@bunbocoba.vn", 3),
    ]:
        r = client.post(
            "/api/v1/auth/login", json={"username": email, "password": "12345678"}
        )
        assert r.status_code == 200, r.text
        h = {"Authorization": "Bearer " + r.json()["access_token"]}
        profile = client.get("/api/v1/merchant/profile", headers=h)
        assert profile.json()["profile"]["restaurant_id"] == rid
        sessions[rid] = h
    customer = client.post(
        "/api/v1/auth/login",
        json={"username": "khachhang@labep.vn", "password": "12345678"},
    )
    assert customer.status_code == 200
    h = {"Authorization": "Bearer " + customer.json()["access_token"]}
    r = client.post(
        "/api/v1/customer/cart/items", headers=h, json={"dish_id": 20, "quantity": 1}
    )
    assert r.status_code in (200, 201), r.text
    r = client.post(
        "/api/v1/customer/orders", headers=h, json={**CHECKOUT, "voucher_code": None}
    )
    assert r.status_code in (200, 201), r.text
    oid = r.json()["id"]
    for rid in (1, 2, 3):
        orders = client.get("/api/v1/merchant/orders", headers=sessions[rid]).json()[
            "orders"
        ]
        assert (oid in {o["id"] for o in orders}) == (rid == 2)
