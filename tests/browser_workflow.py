"""Optional real-browser regression checks. Run only against an isolated seeded database.

Start the application, set BROWSER_BASE_URL, then run this file after installing playwright.
BROWSER_EXECUTABLE may select a locally installed Chromium/headless-shell binary.
"""

import json
import os
from io import BytesIO
from pathlib import Path
import uuid
import httpx
from PIL import Image
from playwright.sync_api import sync_playwright

BASE = os.getenv("BROWSER_BASE_URL", "http://127.0.0.1:8871")
report = {"pages": [], "actions": [], "page_errors": []}
api = httpx.Client(base_url=BASE, timeout=20, trust_env=False)


def login(email):
    r = api.post("/api/v1/auth/login", json={"username": email, "password": "12345678"})
    r.raise_for_status()
    return r.json()


admin = login("admin@labep.vn")
merchant = login("partner@bepnha.vn")
customer = login("khachhang@labep.vn")


def headers(session):
    return {"Authorization": "Bearer " + session["access_token"]}


with sync_playwright() as pw:
    opts = {"headless": True, "args": ["--no-sandbox"]}
    if os.getenv("BROWSER_EXECUTABLE"):
        opts["executable_path"] = os.environ["BROWSER_EXECUTABLE"]
    browser = pw.chromium.launch(**opts)
    contexts = []

    def signed(session):
        ctx = browser.new_context(
            viewport={"width": 1440, "height": 1000},
            geolocation={"latitude": 10.778921, "longitude": 106.691405},
            permissions=["geolocation"],
        )
        ctx.add_init_script(
            'localStorage.setItem("labep-token",'
            + json.dumps(session["access_token"])
            + ');localStorage.setItem("labep-refresh-token",'
            + json.dumps(session["refresh_token"])
            + ');localStorage.setItem("labep-user",'
            + json.dumps(json.dumps(session["user"]))
            + ");"
        )
        # External map tiles/CDN/images are outside these API/interaction assertions.
        ctx.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(BASE)
                else route.abort()
            ),
        )
        contexts.append(ctx)
        p = ctx.new_page()
        p.on("pageerror", lambda err: report["page_errors"].append(str(err)))
        p.on("dialog", lambda dialog: dialog.accept())
        return p

    c = signed(customer)
    m = signed(merchant)
    a = signed(admin)
    unique = uuid.uuid4().hex[:8]
    driver_email = f"driver-{unique}@example.test"
    driver_phone = "091" + str(int(unique, 16)).zfill(9)[-7:]
    kyc_image = BytesIO()
    Image.new("RGB", (40, 40), "white").save(kyc_image, format="PNG")
    driver_created = api.post(
        "/api/v1/admin/partners/create-offline",
        headers=headers(admin),
        data={
            "role": "DRIVER",
            "full_name": "Browser Driver",
            "email": driver_email,
            "phone_number": driver_phone,
            "password": "Password123!",
            "license_plate": f"59E2-{unique[:5]}",
        },
        files={
            doc_type: (f"{doc_type.lower()}.png", kyc_image.getvalue(), "image/png")
            for doc_type in ("CCCD_FRONT", "CCCD_BACK", "DRIVER_LICENSE")
        },
    )
    driver_created.raise_for_status()
    driver_login = api.post(
        "/api/v1/auth/login",
        json={"username": driver_email, "password": "Password123!"},
    )
    driver_login.raise_for_status()
    driver = driver_login.json()
    api.post(
        "/api/v1/wallet/topup", headers=headers(driver), json={"amount": 1000000}
    ).raise_for_status()
    d = signed(driver)

    def visit(p, path):
        r = p.goto(BASE + path, wait_until="domcontentloaded")
        assert r.status == 200
        p.wait_for_timeout(300)
        p.wait_for_function(
            "!document.querySelector('[data-customer-view],[data-merchant-view],[data-driver-view],[data-admin-view]')?.textContent.includes('Đang tải…')"
        )
        assert not p.locator('[role="alert"]:visible').count(), p.locator("body").inner_text()
        report["pages"].append(path)

    for p, paths in [
        (
            c,
            [
                "/",
                "/restaurant/1",
                "/cart",
                "/checkout",
                "/tracking/1",
                "/order-history",
                "/profile",
            ],
        ),
        (
            m,
            [
                "/restaurant/orders",
                "/restaurant/menu",
                "/restaurant/store-info",
                "/restaurant/revenue",
            ],
        ),
        (d, ["/driver/order-board", "/driver/delivery-active", "/driver/earnings"]),
        (
            a,
            [
                "/admin/dashboard",
                "/admin/users",
                "/admin/orders-monitor",
                "/admin/dispatch-monitor",
                "/admin/billing-config",
                "/admin/audit-logs",
            ],
        ),
    ]:
        for path in paths:
            visit(p, path)
    api.delete("/api/v1/customer/cart", headers=headers(customer)).raise_for_status()
    visit(c, "/")
    c.locator("#detail form").wait_for()
    for field in c.locator("#detail fieldset").all():
        if "(bắt buộc)" in field.inner_text():
            field.locator("input").first.check()
    with c.expect_response(
        lambda r: "/api/v1/customer/cart/items" in r.url and r.request.method == "POST"
    ) as response:
        c.locator('#detail button[type="submit"]').click()
    assert response.value.status == 201, response.value.text()
    report["actions"].append("Home -> server cart POST")
    visit(c, "/cart")
    with c.expect_response(
        lambda r: "/api/v1/customer/cart/items/" in r.url and r.request.method == "PUT"
    ) as response:
        c.locator('[data-next="2"]').click()
    assert response.value.status == 200
    assert (
        api.get("/api/v1/customer/cart", headers=headers(customer)).json()["items"][0][
            "quantity"
        ]
        == 2
    )
    report["actions"].append("Cart quantity persisted via PUT")
    visit(c, "/checkout")
    c.locator('[name="address"]').fill("Browser delivery address near restaurant")
    c.locator("[data-location-gps]").click()
    c.wait_for_function("document.querySelector('[name=latitude]').value !== ''")
    c.locator('[name="recipient_name"]').fill("Browser Recipient")
    c.locator('[name="recipient_phone"]').fill("0912888777")
    with c.expect_response(lambda r: r.url.endswith("/checkout/quote")) as response:
        c.locator("[data-quote]").click()
    assert response.value.status == 200, response.value.text()
    with c.expect_response(
        lambda r: r.url.endswith("/api/v1/customer/orders")
        and r.request.method == "POST"
    ) as response:
        c.locator('[data-customer-view] form button[type="submit"]').click()
    assert response.value.status == 201, response.value.text()
    c.wait_for_url("**/tracking/*")
    oid = int(c.url.rsplit("/", 1)[1])
    order = api.get(f"/api/v1/customer/orders/{oid}", headers=headers(customer)).json()
    assert order["recipient_name"] == "Browser Recipient"
    report["actions"].append("Checkout quote -> real order -> live tracking")
    visit(m, "/restaurant/orders")
    m.locator(f'[data-order="{oid}"][data-status="PREPARING"]').click()
    m.locator('[data-stage="preparing"]').click()
    m.locator(f'[data-ready="{oid}"]').wait_for()
    m.locator(f'[data-ready="{oid}"]').click()
    api.patch(
        "/api/v1/driver/status", headers=headers(driver), json={"is_online": True}
    ).raise_for_status()
    api.post(
        "/api/v1/driver/location",
        headers=headers(driver),
        json={"latitude": 10.778921, "longitude": 106.691405},
    ).raise_for_status()
    visit(d, "/driver/order-board")
    d.locator(f'[data-order="{oid}"][data-action="ACCEPT"]').wait_for()
    d.locator(f'[data-order="{oid}"][data-action="ACCEPT"]').click()
    d.wait_for_url("**/driver/delivery-active")
    d.locator('[data-step="ARRIVED_AT_STORE"]').wait_for()
    d.locator('[data-step="ARRIVED_AT_STORE"]').click()
    d.locator('[data-step="PICKED_UP"]').wait_for()
    d.locator('[data-step="PICKED_UP"]').click()
    d.locator("[data-complete]").wait_for()
    d.locator("[data-complete]").click()
    d.locator('dialog[open] [name="cod_collected"]').check()
    with d.expect_response(
        lambda r: r.url.endswith(f"/driver/orders/{oid}/complete")
    ) as response:
        d.locator('dialog[open] button[type="submit"]').click()
    assert response.value.status == 200, response.value.text()
    assert response.value.json()["trip"]["internal_status"] == "COMPLETED"
    report["actions"].append(
        "Merchant accept/ready -> driver offer/accept/arrive/pickup/complete COD"
    )
    visit(d, "/driver/earnings")
    assert order["order_code"] in d.locator("body").inner_text()
    report["actions"].append(
        "Driver earnings renders completed trip from items contract"
    )
    visit(c, "/order-history")
    c.locator(f'[data-detail="{oid}"]').click()
    assert "Browser Recipient" in c.locator("dialog[open]").inner_text()
    c.locator("dialog[open] .app-close").click()
    report["actions"].append("Customer completed order invoice shows stored recipient")
    visit(m, "/restaurant/menu")
    m.locator("[data-add]").click()
    m.locator('dialog[open] [name="name"]').fill("Browser CRUD Dish")
    m.locator('dialog[open] [name="description"]').fill(
        "Persisted description from browser"
    )
    m.locator('dialog[open] [name="price"]').fill("45000")
    with m.expect_response(
        lambda r: r.url.endswith("/api/v1/merchant/dishes")
        and r.request.method == "POST"
    ) as response:
        m.locator('dialog[open] button[type="submit"]').click()
    assert response.value.status == 201, response.value.text()
    dish_id = response.value.json()["dish"]["id"]
    m.locator(f'[data-edit="{dish_id}"]').click()
    m.locator('dialog[open] [name="price"]').fill("46000")
    with m.expect_response(
        lambda r: r.url.endswith(f"/merchant/dishes/{dish_id}")
        and r.request.method == "PUT"
    ) as response:
        m.locator('dialog[open] button[type="submit"]').click()
    assert (
        response.value.status == 200 and response.value.json()["dish"]["price"] == 46000
    )
    with m.expect_response(
        lambda r: r.url.endswith(f"/merchant/dishes/{dish_id}/availability")
    ) as response:
        m.locator(f'[data-toggle="{dish_id}"]').click()
    assert response.value.status == 200 and not response.value.json()["is_available"]
    m.locator(f'[data-delete="{dish_id}"]').click()
    with m.expect_response(
        lambda r: r.url.endswith(f"/merchant/dishes/{dish_id}")
        and r.request.method == "DELETE"
    ) as response:
        m.locator('dialog[open] [data-dialog-confirm]').click()
    assert response.value.status == 200
    report["actions"].append(
        "Merchant dish create/edit/availability/delete persists via v1 API"
    )
    visit(m, "/restaurant/store-info")
    m.locator('[data-merchant-view] [name="name"]').fill("Browser Saved Restaurant")
    with m.expect_response(
        lambda r: r.url.endswith("/merchant/profile") and r.request.method == "PUT"
    ) as response:
        m.locator('[data-merchant-view] button[type="submit"]').click()
    assert (
        response.value.status == 200
        and response.value.json()["profile"]["name"] == "Browser Saved Restaurant"
    )
    report["actions"].append("Merchant store profile save persists")
    visit(a, "/admin/billing-config")
    a.locator('[name="restaurant_commission_rate"]').fill("0")
    with a.expect_response(
        lambda r: r.url.endswith("/admin/settings/fees") and r.request.method == "PUT"
    ) as response:
        a.locator('[data-fees] button[type="submit"]').click()
    assert (
        response.value.status == 200
        and response.value.json()["restaurant_commission_rate"] == 0
    )
    visit(a, "/admin/billing-config")
    assert a.locator('[name="restaurant_commission_rate"]').input_value() == "0"
    report["actions"].append(
        "Admin fees accepts and reloads zero commission without hidden-field overwrite"
    )
    # Force failures without mutating real users/orders: no success toast and exact chosen ID/action.
    visit(a, "/admin/users")
    button = a.locator("[data-user]").first
    uid = button.get_attribute("data-user")
    button.click()
    a.route(
        "**/api/v1/admin/users/*/status",
        lambda route: route.fulfill(status=500, json={"detail": "BROWSER_FORCED_500"}),
    )
    a.locator('dialog[open] [name="reason"]').fill("Browser expected error")
    with a.expect_response(
        lambda r: r.request.method == "PATCH" and "/status" in r.url
    ) as response:
        a.locator('dialog[open] button[type="submit"]').click()
    assert response.value.url.endswith(f"/users/{uid}/status")
    a.locator("#appToast").filter(has_text="BROWSER_FORCED_500").wait_for()
    a.locator("dialog[open] .app-close").click()
    report["actions"].append(
        "Admin user update uses selected ID and displays server error"
    )
    # Ensure the incident table has a real record, independently of seeded timestamps.
    item = order["items"][0]
    api.post(
        "/api/v1/customer/cart/items",
        headers=headers(customer),
        json={
            "dish_id": item["dish_id"],
            "quantity": 1,
            "selected_toppings": [
                {"group": t["group"], "option": t["option"]}
                for t in item["selected_toppings"]
            ],
        },
    ).raise_for_status()
    incident = api.post(
        "/api/v1/customer/orders",
        headers=headers(customer),
        json={
            "delivery_address": {
                "address": "Browser incident fixture",
                "latitude": 10.778921,
                "longitude": 106.691405,
            },
            "payment_method": "COD",
        },
    )
    incident.raise_for_status()
    api.patch(
        f"/api/v1/merchant/orders/{incident.json()['id']}/status",
        headers=headers(merchant),
        json={"status": "PREPARING"},
    ).raise_for_status()
    # Only the disposable fixture's timestamp is aged to expose an active incident.
    import psycopg2

    with psycopg2.connect(
        os.environ["DATABASE_URL"].replace("postgresql+psycopg2://", "postgresql://")
    ) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE orders SET created_at = CURRENT_TIMESTAMP - INTERVAL '2 hours' WHERE id=%s",
                (incident.json()["id"],),
            )
    visit(a, "/admin/orders-monitor")
    selected = str(incident.json()["id"])
    button = a.locator(f'[data-order="{selected}"]')
    button.wait_for()
    button.click()
    a.locator('dialog[open] [name="action"]').select_option("redispatch")
    a.locator('dialog[open] [name="reason"]').fill("Browser expected redispatch error")
    a.route(
        "**/api/v1/admin/orders/*/redispatch",
        lambda route: route.fulfill(
            status=500, json={"detail": "BROWSER_REDISPATCH_500"}
        ),
    )
    with a.expect_response(
        lambda r: r.request.method == "POST" and "/redispatch" in r.url
    ) as response:
        a.locator('dialog[open] button[type="submit"]').click()
    assert response.value.url.endswith(f"/orders/{selected}/redispatch")
    a.locator("#appToast").filter(has_text="BROWSER_REDISPATCH_500").wait_for()
    report["actions"].append(
        "Admin redispatch calls redispatch, never cancel; selected ID and errors preserved"
    )
    assert not report["page_errors"], report["page_errors"]
    for ctx in contexts:
        ctx.close()
    browser.close()
Path(os.getenv("BROWSER_REPORT", "browser-results.json")).write_text(
    json.dumps(report, ensure_ascii=False, indent=2)
)
print(json.dumps(report, ensure_ascii=False, indent=2))
