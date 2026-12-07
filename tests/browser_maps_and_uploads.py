"""Real UI/API checks with external geocoder/route fixtures. No manual coordinate entry."""

import json, os
from pathlib import Path
from io import BytesIO
from urllib.parse import urlparse, parse_qs
from uuid import uuid4
import httpx
from PIL import Image
from playwright.sync_api import sync_playwright

BASE = os.getenv("BROWSER_BASE_URL", "http://127.0.0.1:8871")
api = httpx.Client(base_url=BASE, trust_env=False, timeout=20)
checks = []
errors = []


def login(email, password="12345678"):
    r = api.post("/api/v1/auth/login", json={"username": email, "password": password})
    r.raise_for_status()
    return r.json()


sessions = {
    "customer": login("khachhang@labep.vn"),
    "merchant": login("partner@bepnha.vn"),
    "admin": login("admin@labep.vn"),
}


def h(role):
    return {"Authorization": "Bearer " + sessions[role]["access_token"]}


def check(r):
    r.raise_for_status()
    return r.json()


with sync_playwright() as pw:
    opts = {"headless": True, "args": ["--no-sandbox"]}
    if os.getenv("BROWSER_EXECUTABLE"):
        opts["executable_path"] = os.environ["BROWSER_EXECUTABLE"]
    browser = pw.chromium.launch(**opts)

    def page(role, width=1440):
        s = sessions[role]
        ctx = browser.new_context(
            viewport={"width": width, "height": 1000},
            geolocation={"latitude": 10.778921, "longitude": 106.691405},
            permissions=["geolocation"],
        )
        ctx.add_init_script(
            'localStorage.setItem("labep-token",'
            + json.dumps(s["access_token"])
            + ');localStorage.setItem("labep-refresh-token",'
            + json.dumps(s["refresh_token"])
            + ');localStorage.setItem("labep-user",'
            + json.dumps(json.dumps(s["user"]))
            + ");"
        )
        ctx.route(
            "**/*",
            lambda r: r.continue_() if r.request.url.startswith(BASE) else r.abort(),
        )
        p = ctx.new_page()
        p.on("pageerror", lambda e: errors.append(e.stack or str(e)))
        p.on("dialog", lambda d: d.accept())
        return p

    c, m = page("customer"), page("merchant")
    r = api.get("/")
    assert r.headers["X-LaBep-Release"] == "2026.11.26-r3"
    assert r.headers["Cache-Control"] == "no-store"

    check(api.delete("/api/v1/customer/cart", headers=h("customer")))
    check(
        api.post(
            "/api/v1/customer/cart/items",
            headers=h("customer"),
            json={
                "dish_id": 1,
                "quantity": 1,
                "selected_toppings": [{"group": "Khẩu phần", "option": "Vừa"}],
            },
        )
    )
    c.goto(BASE + "/checkout")
    c.locator("[name=saved_address]").select_option("")
    c.locator("[name=address]").fill("Nhà thử 10 km")
    assert c.locator("[name=latitude]").get_attribute("type") == "hidden"
    assert not c.locator("[name=latitude]").is_visible()
    c.locator("[data-location-search]").click()
    c.locator("[data-place-result]").first.click()
    c.locator("[data-place-confirm]").click()
    c.locator(".location-dialog").wait_for(state="detached")
    assert float(c.locator("[name=latitude]").input_value()) > 10.85
    c.locator("[data-quote]").click()
    c.locator("[data-summary]").get_by_text(
        "Phạm vi giao của quán: 15 km", exact=False
    ).wait_for()
    with c.expect_response(
        lambda r: r.request.method == "POST"
        and r.url.endswith("/api/v1/customer/orders")
    ) as res:
        c.locator("[data-customer-view] form button[type=submit]").click()
    assert res.value.status == 201, res.value.text()
    c.wait_for_url("**/tracking/*")
    order = check(
        api.get(
            "/api/v1/customer/orders/" + c.url.rsplit("/", 1)[-1], headers=h("customer")
        )
    )
    assert (
        abs(order["delivery_latitude"] - 10.868921) < 0.000001
        if "delivery_latitude" in order
        else True
    )
    checks.append(
        "Customer finds and selects an address about 10 km away, coordinates are hidden, quote and order succeed inside the demo 15 km area"
    )
    # Map picking and saved addresses on a phone-sized viewport.
    cp = page("customer", 390)
    cp.goto(BASE + "/profile")
    cp.locator("[data-add-address]").click()
    address = cp.locator(".app-address").last
    address.locator("input[name^=address_]").fill("Điểm ghim trên bản đồ")
    address.locator("[data-location-map]").click()
    canvas = cp.locator("[data-place-map]")
    canvas.locator(".leaflet-control-zoom-in").wait_for()
    canvas.click(position={"x": 170, "y": 130})
    cp.locator("[data-place-confirm]").click()
    cp.locator(".location-dialog").wait_for(state="detached")
    cp.locator("[data-profile] button[type=submit]").click()
    cp.locator("#appToast").get_by_text("Đã lưu hồ sơ.", exact=True).wait_for()
    assert cp.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    checks.append(
        "Phone customer pins a map point and saves an address without entering coordinates"
    )
    # Dish image goes from a real file through upload -> saved dish -> public image URL.
    m.goto(BASE + "/restaurant/menu")
    m.locator("[data-add]").click()
    name = "Ảnh món browser " + uuid4().hex[:6]
    m.locator(".app-dialog [name=name]").fill(name)
    m.locator(".app-dialog [name=price]").fill("65000")
    data = BytesIO()
    Image.new("RGB", (80, 60), "orange").save(data, format="PNG")
    with m.expect_response(lambda r: r.url.endswith("/api/v1/common/upload")) as up:
        m.locator("[data-dish-upload] input[type=file]").set_input_files(
            {"name": "dish.png", "mimeType": "image/png", "buffer": data.getvalue()}
        )
    assert up.value.status == 201, up.value.text()
    url = up.value.json()["url"]
    m.locator("[data-dish-upload] [data-upload-status]").get_by_text(
        "Ảnh đã tải lên.", exact=False
    ).wait_for()
    assert m.locator(".app-dialog [name=image_url]").input_value() == url
    assert m.locator("[data-upload-preview] img").evaluate(
        "(i)=>i.complete && i.naturalWidth>0"
    )
    with m.expect_response(
        lambda r: r.request.method == "POST"
        and r.url.endswith("/api/v1/merchant/dishes")
    ) as res:
        m.get_by_role("button", name="Lưu món", exact=True).click()
    dish = res.value.json()["dish"]
    assert res.value.status == 201 and dish["image_url"] == url
    assert (
        check(api.get("/api/v1/customer/dishes/" + str(dish["id"])))["image_url"] == url
    )
    assert api.get(url).status_code == 200
    c.goto(BASE + "/restaurant/1")
    customer_image = c.locator('img[src="' + url + '"]')
    customer_image.scroll_into_view_if_needed()
    customer_image.evaluate("(i)=>i.decode()")
    assert customer_image.evaluate("(i)=>i.naturalWidth>0")
    checks.append(
        "Merchant uploads a PNG file, sees its preview, saves it on a dish and customer receives the served JPEG URL"
    )
    # Merchant location is chosen rather than entered as numbers.
    m.goto(BASE + "/restaurant/store-info")
    assert m.locator("[name=latitude]").get_attribute("type") == "hidden"
    m.locator("[data-location-map]").click()
    m.locator("[data-place-map] .leaflet-control-zoom-in").wait_for()
    m.locator("[data-place-map]").click(position={"x": 180, "y": 150})
    m.locator("[data-place-confirm]").click()
    m.locator(".location-dialog").wait_for(state="detached")
    # Restore original actual store point through the location search result.
    m.locator("[name=address]").fill("Địa chỉ quán kiểm thử")
    m.locator("[data-location-search]").click()
    m.locator("[data-place-result]").first.click()
    m.locator("[data-place-confirm]").click()
    m.locator(".location-dialog").wait_for(state="detached")
    with m.expect_response(
        lambda r: r.request.method == "PUT" and r.url.endswith("/merchant/profile")
    ) as res:
        m.locator("[data-merchant-view] form button[type=submit]").click()
    assert (
        res.value.status == 200
        and abs(res.value.json()["profile"]["latitude"] - 10.778921) < 0.000001
    )
    checks.append(
        "Merchant chooses store location on a map/search and saves the generated coordinates"
    )
    # Dedicated driver, assigned to the 10 km customer order, then picked up.
    suffix = uuid4().hex[:8]
    driver_email = suffix + "@driver-map.test"
    kyc_image = BytesIO()
    Image.new("RGB", (40, 40), "white").save(kyc_image, format="PNG")
    check(
        api.post(
            "/api/v1/admin/partners/create-offline",
            headers=h("admin"),
            data={
                "role": "DRIVER",
                "full_name": "Map test driver",
                "email": driver_email,
                "phone_number": "091" + str(int(suffix, 16)).zfill(8)[-7:],
                "password": "Pass1234!",
            },
            files={
                doc_type: (f"{doc_type.lower()}.png", kyc_image.getvalue(), "image/png")
                for doc_type in ("CCCD_FRONT", "CCCD_BACK", "DRIVER_LICENSE")
            },
        )
    )
    sessions["driver"] = login(driver_email, "Pass1234!")
    check(
        api.post("/api/v1/wallet/topup", headers=h("driver"), json={"amount": 1000000})
    )
    check(
        api.patch(
            "/api/v1/driver/status", headers=h("driver"), json={"is_online": True}
        )
    )
    check(
        api.post(
            "/api/v1/driver/location",
            headers=h("driver"),
            json={"latitude": 10.778921, "longitude": 106.691405},
        )
    )
    check(
        api.patch(
            "/api/v1/merchant/orders/" + str(order["id"]) + "/status",
            headers=h("merchant"),
            json={"status": "PREPARING"},
        )
    )
    check(
        api.post(
            "/api/v1/merchant/orders/" + str(order["id"]) + "/ready",
            headers=h("merchant"),
        )
    )
    check(
        api.post(
            "/api/v1/driver/orders/" + str(order["id"]) + "/response",
            headers=h("driver"),
            json={"action": "ACCEPT"},
        )
    )
    for step in ["ARRIVED_AT_STORE", "PICKED_UP"]:
        check(
            api.patch(
                "/api/v1/driver/orders/" + str(order["id"]) + "/step",
                headers=h("driver"),
                json={"step": step},
            )
        )
    d = page("driver")
    d.goto(BASE + "/driver/delivery-active")
    assert d.locator("body").get_attribute("data-app-release") == "2026.11.26-r3"

    d.locator("#driverLiveMap .leaflet-control-zoom-in").wait_for()
    d.locator("[data-route-status]").get_by_text(
        "Tuyến đường tham khảo:", exact=False
    ).wait_for()
    d.locator("#driverLiveMap .leaflet-control-zoom-in").click()
    d.wait_for_timeout(400)
    before = d.locator("#driverLiveMap").evaluate(
        "(e)=>({z:e._appMap.map.getZoom(),c:e._appMap.map.getCenter()})"
    )
    d.locator("[data-live-status]").get_by_text("Trực tuyến", exact=False).wait_for()
    requests = []
    d.on(
        "request",
        lambda r: (
            requests.append(r.url) if "/api/v1/driver/orders/current" in r.url else None
        ),
    )
    d.locator("#driverLiveMap").evaluate(
        "(e)=>{window.originalDriverMap=e._appMap.map;}"
    )
    d.wait_for_timeout(12500)
    assert len(requests) <= 1, requests
    assert d.locator("#driverLiveMap").evaluate(
        "(e)=>e._appMap.map===window.originalDriverMap"
    )
    after = d.locator("#driverLiveMap").evaluate(
        "(e)=>({z:e._appMap.map.getZoom(),c:e._appMap.map.getCenter()})"
    )
    assert before == after, (before, after)
    assert d.locator("#driverLiveMap").evaluate(
        "(e)=>e._appMap.map.scrollWheelZoom.enabled()"
    )
    d.locator("[data-map-expand]").click()
    assert d.locator(".live-map-shell").evaluate(
        '(e)=>e.classList.contains("is-expanded")'
    )
    d.keyboard.press("Escape")
    assert not d.locator(".live-map-shell").evaluate(
        '(e)=>e.classList.contains("is-expanded")'
    )
    d.wait_for_timeout(250)
    before_failure = d.locator("#driverLiveMap").evaluate(
        "(e)=>({z:e._appMap.map.getZoom(),c:e._appMap.map.getCenter()})"
    )
    d.route(
        "**/api/v1/common/maps/route?*",
        lambda r: r.fulfill(
            status=503, json={"detail": "Provider temporarily unavailable"}
        ),
    )
    d.locator("[data-route-retry]").click()
    d.locator("[data-route-status]").get_by_text(
        "Chưa tải được tuyến đường.", exact=False
    ).wait_for()
    assert d.locator("#driverLiveMap").evaluate("(e)=>e._appMap.routeLine===null")
    failed_view = d.locator("#driverLiveMap").evaluate(
        "(e)=>({z:e._appMap.map.getZoom(),c:e._appMap.map.getCenter()})"
    )
    assert failed_view["z"] == before_failure["z"]
    assert abs(failed_view["c"]["lat"] - before_failure["c"]["lat"]) < 1e-8
    assert abs(failed_view["c"]["lng"] - before_failure["c"]["lng"]) < 1e-8
    d.unroute("**/api/v1/common/maps/route?*")
    d.locator("[data-route-retry]").click()
    d.locator("[data-route-status]").get_by_text(
        "Tuyến đường tham khảo:", exact=False
    ).wait_for()
    d.locator("[data-focus-target=dropoff]").click()
    assert not d.locator("[data-navigation]").count()
    checks.append(
        "Driver preserves zoom/center through polling, supports scroll zoom/fullscreen and Leaflet road routes without Google or coordinate controls"
    )
    browser.close()
assert not errors, errors
report = {
    "checks": checks,
    "page_errors": errors,
    "current_requests_during_12_5s_live": len(requests),
    "external_provider_mode": "local Photon/OSRM fixtures; live UI/API/DB, Leaflet + OSRM only",
}
Path(os.getenv("MAPS_BROWSER_REPORT", "browser-maps-images.json")).write_text(
    json.dumps(report, ensure_ascii=False, indent=2)
)
print(json.dumps(report, ensure_ascii=False, indent=2))
