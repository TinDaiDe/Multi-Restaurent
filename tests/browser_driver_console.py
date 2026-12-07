"""Driver 30/70 layout and explicit accept/complete lifecycle on a disposable live app."""

import json, os
from io import BytesIO
from pathlib import Path
from uuid import uuid4
import httpx
from PIL import Image
from playwright.sync_api import sync_playwright

BASE = os.getenv("BROWSER_BASE_URL", "http://127.0.0.1:8871")
api = httpx.Client(base_url=BASE, trust_env=False, timeout=25)
checks = []
errors = []


def checked(r):
    r.raise_for_status()
    return r.json()


def login(email, password="12345678"):
    return checked(
        api.post("/api/v1/auth/login", json={"username": email, "password": password})
    )


def headers(s):
    return {"Authorization": "Bearer " + s["access_token"]}


admin = login("admin@labep.vn")
merchant = login("partner@bepnha.vn")
customer = login("khachhang@labep.vn")
key = uuid4().hex[:10]
driver_email = key + "@console.test"
kyc_image = BytesIO()
Image.new("RGB", (40, 40), "white").save(kyc_image, format="PNG")
checked(
    api.post(
        "/api/v1/admin/partners/create-offline",
        headers=headers(admin),
        data={
            "role": "DRIVER",
            "full_name": "Console driver",
            "email": driver_email,
            "phone_number": "09" + str(int(key, 16))[:8].zfill(8),
            "password": "Pass1234!",
        },
        files={
            doc_type: (f"{doc_type.lower()}.png", kyc_image.getvalue(), "image/png")
            for doc_type in ("CCCD_FRONT", "CCCD_BACK", "DRIVER_LICENSE")
        },
    )
)
driver = login(driver_email, "Pass1234!")
checked(
    api.post("/api/v1/wallet/topup", headers=headers(driver), json={"amount": 1000000})
)
checked(
    api.post("/api/v1/wallet/topup", headers=headers(customer), json={"amount": 250000})
)
GPS = {"latitude": 10.778921, "longitude": 106.691405}
checked(
    api.patch(
        "/api/v1/driver/status", headers=headers(driver), json={"is_online": True}
    )
)
checked(api.post("/api/v1/driver/location", headers=headers(driver), json=GPS))


def order(method):
    checked(api.delete("/api/v1/customer/cart", headers=headers(customer)))
    checked(
        api.post(
            "/api/v1/customer/cart/items",
            headers=headers(customer),
            json={
                "dish_id": 1,
                "quantity": 1,
                "selected_toppings": [{"group": "Khẩu phần", "option": "Vừa"}],
            },
        )
    )
    o = checked(
        api.post(
            "/api/v1/customer/orders",
            headers=headers(customer),
            json={
                "delivery_address": {"address": "Console test dropoff", **GPS},
                "payment_method": method,
            },
        )
    )
    checked(
        api.patch(
            "/api/v1/merchant/orders/" + str(o["id"]) + "/status",
            headers=headers(merchant),
            json={"status": "PREPARING"},
        )
    )
    checked(
        api.post(
            "/api/v1/merchant/orders/" + str(o["id"]) + "/ready",
            headers=headers(merchant),
        )
    )
    return o


prepaid = order("WALLET")
checked(api.post("/api/v1/driver/location", headers=headers(driver), json=GPS))
image = BytesIO()
Image.new("RGB", (40, 40), "green").save(image, format="PNG")
with sync_playwright() as pw:
    options = {"headless": True, "args": ["--no-sandbox"]}
    if os.getenv("BROWSER_EXECUTABLE"):
        options["executable_path"] = os.environ["BROWSER_EXECUTABLE"]
    browser = pw.chromium.launch(**options)

    def page(width=1440, height=960):
        ctx = browser.new_context(
            viewport={"width": width, "height": height},
            geolocation=GPS,
            permissions=["geolocation"],
        )
        ctx.add_init_script(
            'localStorage.setItem("labep-token",'
            + json.dumps(driver["access_token"])
            + ');localStorage.setItem("labep-refresh-token",'
            + json.dumps(driver["refresh_token"])
            + ');localStorage.setItem("labep-user",'
            + json.dumps(json.dumps(driver["user"]))
            + ");"
        )
        ctx.route(
            "**/*",
            lambda r: r.continue_() if r.request.url.startswith(BASE) else r.abort(),
        )
        p = ctx.new_page()
        p.on("pageerror", lambda e: errors.append(str(e)))
        return p

    p = page()
    p.goto(BASE + "/driver/order-board")
    oid = str(prepaid["id"])
    p.locator('[data-preview="' + oid + '"]').wait_for()
    p.locator('[data-preview="' + oid + '"]').click()
    p.locator('[data-selected-order="' + oid + '"]').wait_for()
    assert "Đã thanh toán" in p.locator(".driver-cod-label").inner_text()
    assert (
        p.locator("[data-route-summary]")
        .get_by_text("Thu nhập dự kiến", exact=True)
        .is_visible()
    )
    left, right = (
        p.locator(".driver-offer-pane").bounding_box(),
        p.locator(".driver-trip-pane").bounding_box(),
    )
    assert abs(left["width"] / right["width"] - 3 / 7) < 0.035, (left, right)
    assert abs(left["y"] - right["y"]) < 1
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    assert p.evaluate("document.documentElement.scrollHeight<=innerHeight+1")
    p.locator("#driverLiveMap").evaluate("(e)=>window.consoleMap=e._appMap.map")
    if os.getenv("DRIVER_SCREENSHOT_DIR"):
        folder = Path(os.environ["DRIVER_SCREENSHOT_DIR"])
        folder.mkdir(exist_ok=True, parents=True)
        p.screenshot(path=str(folder / "driver-console-desktop.png"))
    checks.append(
        "Desktop uses 30/70 offer and route-detail panes; prepaid collection label is separate from positive driver fare/income"
    )
    p.locator('[data-action=ACCEPT][data-order="' + oid + '"]').click()
    p.wait_for_url("**/driver/delivery-active")
    p.locator("[data-step=ARRIVED_AT_STORE]").wait_for()
    assert p.locator("#driverLiveMap").evaluate(
        "(e)=>e._appMap.map===window.consoleMap"
    )
    for width, height in [(390, 844), (768, 1024)]:
        active_mobile = page(width, height)
        active_mobile.goto(BASE + "/driver/delivery-active")
        active_mobile.locator('[data-selected-order="' + oid + '"]').wait_for()
        assert active_mobile.evaluate(
            "document.documentElement.scrollWidth<=innerWidth+1"
        )
        if os.getenv("DRIVER_SCREENSHOT_DIR") and width == 390:
            active_mobile.screenshot(
                path=str(
                    Path(os.environ["DRIVER_SCREENSHOT_DIR"])
                    / "driver-console-active-phone.png"
                )
            )
        active_mobile.context.close()
    p.locator("[data-step=ARRIVED_AT_STORE]").click()
    p.locator("[data-step=PICKED_UP]:not([disabled])").click()
    p.locator("[data-complete]").click()
    p.locator(".app-dialog [name=proof]").set_input_files(
        {"name": "delivery.png", "mimeType": "image/png", "buffer": image.getvalue()}
    )
    p.locator(".app-dialog button[type=submit]").click()
    p.locator("[data-driver-notice]").get_by_text("Đã hoàn tất", exact=False).wait_for()
    assert (
        checked(api.get("/api/v1/driver/orders/current", headers=headers(driver)))[
            "trip"
        ]
        is None
    )
    assert p.locator("[data-current-card]").count() == 0
    assert p.locator("[data-step]").count() == 0
    assert p.locator("#driverLiveMap").evaluate(
        "(e)=>e._appMap.map===window.consoleMap"
    )
    checks.append(
        "Accept, arrive, pickup and prepaid image completion keep the same Leaflet map; completion clears the current trip without auto-accepting another"
    )
    cod = order("COD")
    cid = str(cod["id"])
    checked(api.post("/api/v1/driver/location", headers=headers(driver), json=GPS))
    p.locator('[data-preview="' + cid + '"]').wait_for()
    p.locator('[data-preview="' + cid + '"]').click()
    p.locator('[data-selected-order="' + cid + '"]').wait_for()
    assert "XEM TRƯỚC" in p.locator("[data-live] .driver-state-pill").inner_text()
    assert (
        checked(api.get("/api/v1/driver/orders/current", headers=headers(driver)))[
            "trip"
        ]
        is None
    )
    p.locator('[data-action=ACCEPT][data-order="' + cid + '"]').click()
    p.locator("[data-step=ARRIVED_AT_STORE]").click()
    p.locator("[data-step=PICKED_UP]:not([disabled])").click()
    p.locator("[data-complete]").click()
    p.locator(".app-dialog [name=cod_collected]").check()
    p.locator(".app-dialog button[type=submit]").click()
    p.locator("[data-driver-notice]").get_by_text(
        cod["order_code"], exact=False
    ).wait_for()
    assert (
        checked(api.get("/api/v1/driver/orders/current", headers=headers(driver)))[
            "trip"
        ]
        is None
    )
    checks.append(
        "A new COD offer remains preview-only until explicit acceptance; completion confirms collected cash and returns to an idle driver"
    )
    for width, height in [(390, 844), (768, 1024)]:
        mobile = page(width, height)
        mobile.goto(BASE + "/driver/order-board")
        mobile.locator(".driver-dispatch-grid").wait_for()
        assert mobile.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        assert (
            mobile.locator(
                "input[name=latitude]:visible,input[name=longitude]:visible"
            ).count()
            == 0
        )
        if os.getenv("DRIVER_SCREENSHOT_DIR") and width == 390:
            mobile.screenshot(
                path=str(
                    Path(os.environ["DRIVER_SCREENSHOT_DIR"])
                    / "driver-console-phone.png"
                )
            )
        mobile.context.close()
    checks.append(
        "Phone and tablet stack the offer/map panes without horizontal overflow or coordinate fields"
    )
    browser.close()
assert not errors, errors
report = {
    "checks": checks,
    "page_errors": errors,
    "external_provider_mode": "local Photon/OSRM fixtures; real UI/API/database",
}
Path(os.getenv("DRIVER_BROWSER_REPORT", "browser-driver-console.json")).write_text(
    json.dumps(report, ensure_ascii=False, indent=2)
)
print(json.dumps(report, ensure_ascii=False, indent=2))
