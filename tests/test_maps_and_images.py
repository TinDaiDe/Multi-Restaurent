"""Map-provider contracts, delivery-area upgrade and persisted image uploads."""

from datetime import timedelta
from io import BytesIO
import json
from pathlib import Path
from decimal import Decimal
import pytest
from fastapi import HTTPException
from PIL import Image
from sqlalchemy import text, delete
from app.services.maps import MapsService
from app.model.entities import Restaurant
from app.model.operations import SystemConfig
from app.services.auth import issue_token
from tests.test_customer_api import add_item, CHECKOUT, P


def test_public_maps_config_never_exposes_keys(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_BROWSER_KEY", "DO-NOT-EXPOSE")
    r = client.get("/api/v1/common/maps/config", headers={"Authorization": ""})
    assert r.status_code == 200 and r.json()["provider"] == "osm"
    assert "DO-NOT-EXPOSE" not in r.text and "AUTH_SECRET" not in r.text


def test_maps_auth_and_coordinate_validation(client):
    assert (
        client.get(
            "/api/v1/common/maps/search?q=Hanoi", headers={"Authorization": ""}
        ).status_code
        == 401
    )
    assert (
        client.get("/api/v1/common/maps/search?q=Hanoi&latitude=10").status_code == 422
    )
    assert (
        client.get("/api/v1/common/maps/reverse?latitude=91&longitude=10").status_code
        == 422
    )
    assert client.get("/api/v1/common/maps/search?q=ab").status_code == 422


def test_photon_search_and_reverse_preserve_coordinate_order(client, monkeypatch):
    calls = []
    data = {
        "features": [
            {
                "geometry": {"coordinates": [106.69, 10.77]},
                "properties": {
                    "name": "Bếp Nhà",
                    "housenumber": "124",
                    "street": "Minh Khai",
                    "city": "Hồ Chí Minh",
                },
            }
        ]
    }

    def fetch(*args):
        calls.append(args[-1])
        return data

    monkeypatch.setattr(MapsService, "_request_json", fetch)
    for url in [
        "/api/v1/common/maps/search?q=Minh%20Khai&latitude=10&longitude=106",
        "/api/v1/common/maps/reverse?latitude=10.77&longitude=106.69",
    ]:
        r = client.get(url)
        assert r.status_code == 200, r.text
        assert (
            r.json()["items"][0]["latitude"] == 10.77
            and r.json()["items"][0]["longitude"] == 106.69
        )
    assert "countrycode=VN" in calls[0] and "lat=10.0" in calls[0]


def test_road_route_uses_returned_shortest_alternative_and_no_fake_line(
    client, monkeypatch
):
    route = {
        "code": "Ok",
        "routes": [
            {
                "distance": 2000,
                "duration": 300,
                "geometry": {"coordinates": [[106, 10], [106.2, 10.2]]},
            },
            {
                "distance": 1500,
                "duration": 400,
                "geometry": {"coordinates": [[106, 10], [106.1, 10.1], [106.2, 10.2]]},
            },
        ],
    }
    monkeypatch.setattr(MapsService, "_request_json", lambda *a: route)
    url = "/api/v1/common/maps/route?from_latitude=10&from_longitude=106&to_latitude=10.2&to_longitude=106.2"
    r = client.get(url)
    assert r.status_code == 200, r.text
    assert r.json()["distance_km"] == 1.5 and len(r.json()["points"]) == 3
    monkeypatch.setattr(
        MapsService, "_request_json", lambda *a: {"code": "NoRoute", "routes": []}
    )
    assert client.get(url).status_code == 404


def test_map_proxy_caches_and_bounds_request_rate(monkeypatch):
    import app.services.maps as service

    MapsService._cache.clear()
    MapsService._last_call.clear()

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def read(self, limit):
            return b'{"features":[]}'

    requests = []
    monkeypatch.setattr(
        service,
        "urlopen",
        lambda req, timeout: (requests.append(req.full_url) or Response()),
    )
    MapsService._request_json("test", "https://test.invalid/one")
    MapsService._request_json("test", "https://test.invalid/one")
    assert len(requests) == 1
    with pytest.raises(HTTPException) as exc:
        MapsService._request_json("test", "https://test.invalid/two")
    assert exc.value.status_code == 429
    MapsService._cache.clear()
    MapsService._last_call.clear()


def test_ten_kilometre_order_and_custom_area_are_enforced(client):
    add_item(client)
    far = {
        "address": "Điểm giao thử cách quán khoảng 10 km",
        "latitude": 10.868921,
        "longitude": 106.691405,
    }
    payload = {**CHECKOUT, "delivery_address": far}
    q = client.post(P + "/checkout/quote", json=payload)
    assert q.status_code == 200, q.text
    assert (
        9 < q.json()["distance_km"] < 11
        and q.json()["max_delivery_radius_km"] == 15
        and q.json()["can_checkout"]
    )
    with client.db_factory() as db:
        db.get(Restaurant, 1).max_delivery_radius_km = 7
        db.commit()
    q = client.post(P + "/checkout/quote", json=payload).json()
    assert not q["can_checkout"] and "7 km" in q["delivery_restriction_reason"]
    assert client.post(P + "/orders", json=payload).status_code == 422
    r = client.put(
        "/api/v1/merchant/profile",
        headers={"Authorization": "Bearer " + issue_token(2)},
        json={"max_delivery_radius_km": 15},
    )
    assert r.status_code == 200, r.text
    assert client.post(P + "/orders", json=payload).status_code == 201


def test_delivery_area_migration_preserves_existing_custom_rules(client):
    script = (
        Path(__file__).resolve().parents[1]
        / "migrations/013_maps_and_delivery_demo.sql"
    ).read_text()
    with client.db_factory() as db:
        marker = "DEMO_DELIVERY_RADIUS_V13_MIGRATED"
        db.execute(delete(SystemConfig).where(SystemConfig.key == marker))
        db.get(Restaurant, 1).max_delivery_radius_km = 5
        db.commit()
        db.execute(text(script))
        db.commit()
        db.expire_all()
        assert db.get(Restaurant, 1).max_delivery_radius_km == 5
        db.get(Restaurant, 1).max_delivery_radius_km = 7
        db.commit()
        db.execute(text(script))
        db.commit()
        db.expire_all()
        assert (
            db.get(Restaurant, 1).max_delivery_radius_km == 7
        ), "A repeat upgrade must preserve a merchant choice"
        db.execute(delete(SystemConfig).where(SystemConfig.key == marker))
        db.commit()
        db.execute(text(script))
        db.commit()
        db.expire_all()
        assert db.get(Restaurant, 1).max_delivery_radius_km == 15


def test_dish_image_upload_is_reencoded_persisted_and_served(client):
    image = BytesIO()
    Image.new("RGB", (24, 24), "orange").save(image, format="PNG")
    h = {"Authorization": "Bearer " + issue_token(2)}
    r = client.post(
        "/api/v1/common/upload",
        headers=h,
        files={"file": ("food.png", image.getvalue(), "image/png")},
        data={"category": "dish"},
    )
    assert r.status_code == 201, r.text
    url = r.json()["url"]
    r = client.put("/api/v1/merchant/dishes/1", headers=h, json={"image_url": url})
    assert r.status_code == 200, r.text
    assert client.get(P + "/dishes/1").json()["image_url"] == url
    photo = client.get(url, headers={"Authorization": ""})
    assert photo.status_code == 200 and photo.headers["content-type"].startswith(
        "image/jpeg"
    )
    assert Image.open(BytesIO(photo.content)).size == (24, 24)
