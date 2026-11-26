"""Bounded proxy for optional place search and road routing. No provider key is required in demo mode."""

import json
import math
import os
import time
from collections import OrderedDict
from threading import Lock
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from fastapi import HTTPException


class MapsService:
    _cache = OrderedDict()
    _lock = Lock()
    _last_call = {}

    @staticmethod
    def config():
        return {
            "provider": "osm",
            "search_available": True,
            "attribution": "© OpenStreetMap contributors / Photon",
            "default_center": {"latitude": 10.778921, "longitude": 106.691405},
        }

    @classmethod
    def _request_json(cls, provider, url):
        with cls._lock:
            cached = cls._cache.get(url)
            if cached and cached[0] > time.monotonic():
                cls._cache.move_to_end(url)
                return cached[1]
            now = time.monotonic()
            if now - cls._last_call.get(provider, 0) < 1:
                raise HTTPException(429, "Vui lòng đợi một giây rồi tìm lại.")
            cls._last_call[provider] = now
        try:
            req = Request(
                url,
                headers={
                    "User-Agent": "LaBep-FoodDelivery-Demo/1.0",
                    "Accept": "application/json",
                },
            )
            with urlopen(req, timeout=6) as response:
                raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError("Provider response exceeds limit")
            data = json.loads(raw)
        except Exception as exc:
            raise HTTPException(
                503,
                "Dịch vụ bản đồ đang bận. Bạn vẫn có thể ghim vị trí hoặc dùng GPS.",
            ) from exc
        with cls._lock:
            cls._cache[url] = (time.monotonic() + 300, data)
            while len(cls._cache) > 128:
                cls._cache.popitem(last=False)
        return data

    @staticmethod
    def _places(data):
        items = []
        for feature in data.get("features", [])[:6]:
            coords = feature.get("geometry", {}).get("coordinates", [])
            if len(coords) < 2:
                continue
            lon, lat = coords[:2]
            if (
                not isinstance(lat, (int, float))
                or not isinstance(lon, (int, float))
                or not (-90 <= lat <= 90 and -180 <= lon <= 180)
            ):
                continue
            props = feature.get("properties", {})
            street = " ".join(
                str(props[k]) for k in ("housenumber", "street") if props.get(k)
            )
            parts = [
                props.get("name"),
                street,
                props.get("district"),
                props.get("city"),
                props.get("state"),
                props.get("country"),
            ]
            label = ", ".join(dict.fromkeys(str(x) for x in parts if x))[:350]
            if label:
                items.append({"address": label, "latitude": lat, "longitude": lon})
        return {"items": items, "attribution": "© OpenStreetMap contributors / Photon"}

    @classmethod
    def search(cls, query, latitude=None, longitude=None):
        base = os.getenv("PHOTON_BASE_URL", "https://photon.komoot.io").rstrip("/")
        params = {"q": query, "limit": 6, "countrycode": "VN"}
        if latitude is not None:
            params.update(lat=latitude, lon=longitude)
        return cls._places(
            cls._request_json("geocode", base + "/api/?" + urlencode(params))
        )

    @classmethod
    def reverse(cls, latitude, longitude):
        base = os.getenv("PHOTON_BASE_URL", "https://photon.komoot.io").rstrip("/")
        return cls._places(
            cls._request_json(
                "geocode",
                base
                + "/reverse?"
                + urlencode({"lat": latitude, "lon": longitude, "limit": 1}),
            )
        )

    @classmethod
    def route(cls, from_lat, from_lon, to_lat, to_lon):
        base = os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
        url = (
            base
            + f"/route/v1/driving/{from_lon},{from_lat};{to_lon},{to_lat}?overview=full&geometries=geojson&alternatives=true"
        )
        data = cls._request_json("route", url)
        routes = data.get("routes", [])
        if data.get("code") != "Ok" or not routes:
            raise HTTPException(
                404,
                "Chưa tìm được tuyến đường. Thử chọn lại điểm đến hoặc tải lại tuyến đường.",
            )
        # OSRM suggests driving routes; choose the shortest among returned alternatives.
        candidates = [
            r
            for r in routes
            if isinstance(r.get("distance"), (int, float))
            and math.isfinite(r["distance"])
            and r["distance"] >= 0
        ]
        if not candidates:
            raise HTTPException(502, "Dữ liệu tuyến đường chưa hợp lệ.")
        route = min(candidates, key=lambda r: r["distance"])
        coords = route.get("geometry", {}).get("coordinates", [])
        if (
            len(coords) < 2
            or len(coords) > 30000
            or any(
                len(p) < 2
                or not all(
                    isinstance(v, (int, float)) and math.isfinite(v) for v in p[:2]
                )
                or not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90)
                for p in coords
            )
        ):
            raise HTTPException(502, "Dữ liệu tuyến đường chưa hợp lệ.")
        return {
            "points": [[p[1], p[0]] for p in coords],
            "distance_km": round(route["distance"] / 1000, 2),
            "duration_minutes": round(float(route.get("duration", 0)) / 60, 1),
            "provider": "OSRM",
            "route_type": "shortest_returned_driving_alternative",
            "attribution": "© OpenStreetMap contributors / OSRM",
        }
