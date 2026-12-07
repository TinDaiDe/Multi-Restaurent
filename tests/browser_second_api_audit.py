"""Browser checks for new cancellation/category/order-filter controls; isolated seeded app only."""

import json
import os
from datetime import date
from pathlib import Path
from uuid import uuid4
import httpx
from playwright.sync_api import sync_playwright

BASE = os.getenv("BROWSER_BASE_URL", "http://127.0.0.1:8871")
api = httpx.Client(base_url=BASE, trust_env=False, timeout=20)
checks = []
errors = []
sessions = {}
for role, email in [
    ("customer", "khachhang@labep.vn"),
    ("merchant", "partner@bepnha.vn"),
    ("admin", "admin@labep.vn"),
]:
    r = api.post("/api/v1/auth/login", json={"username": email, "password": "12345678"})
    r.raise_for_status()
    sessions[role] = r.json()


def headers(role):
    return {"Authorization": "Bearer " + sessions[role]["access_token"]}


def order():
    api.delete("/api/v1/customer/cart", headers=headers("customer")).raise_for_status()
    r = api.post(
        "/api/v1/customer/cart/items",
        headers=headers("customer"),
        json={
            "dish_id": 1,
            "quantity": 1,
            "selected_toppings": [{"group": "Khẩu phần", "option": "Vừa"}],
        },
    )
    r.raise_for_status()
    r = api.post(
        "/api/v1/customer/orders",
        headers=headers("customer"),
        json={
            "delivery_address": {
                "address": "124 Nguyễn Thị Minh Khai, Quận 3",
                "latitude": 10.778921,
                "longitude": 106.691405,
            },
            "payment_method": "COD",
        },
    )
    r.raise_for_status()
    return r.json()


with sync_playwright() as pw:
    opts = {"headless": True, "args": ["--no-sandbox"]}
    if os.getenv("BROWSER_EXECUTABLE"):
        opts["executable_path"] = os.environ["BROWSER_EXECUTABLE"]
    browser = pw.chromium.launch(**opts)

    def page(role=None):
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000})
        if role:
            s = sessions[role]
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
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.on("dialog", lambda d: d.accept())
        return p

    c, m, a = page("customer"), page("merchant"), page("admin")
    o = order()
    m.goto(BASE + "/restaurant/orders")
    m.locator(f'[data-order="{o["id"]}"]').first.wait_for()
    c.goto(BASE + "/order-history")
    c.locator(f'[data-cancel="{o["id"]}"]').click()
    c.locator("dialog form [name=reason]").fill("Kiểm thử hủy từ lịch sử")
    with c.expect_response(
        lambda r: r.request.method == "POST"
        and r.url.endswith(f'/orders/{o["id"]}/cancel')
    ) as res:
        c.get_by_role("button", name="Xác nhận hủy đơn", exact=True).click()
    assert res.value.status == 200
    c.locator(".app-dialog").wait_for(state="detached")
    m.locator(f'[data-order="{o["id"]}"]').first.wait_for(state="detached")
    checks.append(
        "Customer cancels from history; merchant board removes the order through realtime refresh"
    )
    o = order()
    c.goto(BASE + f'/tracking/{o["id"]}')
    c.locator("[data-cancel]").click()
    c.get_by_role("button", name="Xác nhận hủy đơn", exact=True).click()
    c.locator("[data-snapshot]").get_by_text("Đơn đã kết thúc", exact=False).wait_for()
    checks.append("Customer cancellation from tracking ends live tracking")
    m.goto(BASE + "/restaurant/menu")
    m.locator("[data-category-add]").click()
    name = "Danh mục browser " + uuid4().hex[:6]
    m.locator(".app-dialog [name=name]").fill(name)
    m.get_by_role("button", name="Lưu danh mục", exact=True).click()
    m.locator(".app-dialog").wait_for(state="detached")
    cats = api.get("/api/v1/merchant/categories", headers=headers("merchant")).json()[
        "categories"
    ]
    cat = next(x for x in cats if x["name"] == name)
    m.locator(f'[data-category-edit="{cat["id"]}"]').click()
    m.locator(".app-dialog [name=name]").fill(name + " sửa")
    m.get_by_role("button", name="Lưu danh mục", exact=True).click()
    m.locator(".app-dialog").wait_for(state="detached")
    m.locator(f'[data-category-delete="{cat["id"]}"]').click()
    m.locator('dialog[open] [data-dialog-confirm]').click()
    m.locator(f'[data-category-delete="{cat["id"]}"]').wait_for(state="detached")
    checks.append(
        "Merchant creates, renames and deletes a category through UI and APIs"
    )
    m.goto(BASE + "/restaurant/orders")
    m.locator("[name=status]").select_option("CANCELLED")
    with m.expect_response(
        lambda r: "/api/v1/merchant/orders?" in r.url and "status=CANCELLED" in r.url
    ) as res:
        m.get_by_role("button", name="Lọc đơn hàng", exact=True).click()
    body = res.value.json()
    assert res.value.status == 200 and all(
        x["status"] == "CANCELLED" for x in body["orders"]
    )
    m.locator('button[data-page="0"]').wait_for()
    assert m.locator('button[data-page="0"]').is_disabled()
    checks.append(
        "Merchant status filter calls paginated orders API with correct query"
    )
    a.goto(BASE + "/admin/dashboard")
    a.get_by_text("Thưởng tài xế do sàn chi", exact=True).wait_for()
    a.get_by_text("Phí sàn sau trợ giá & thưởng", exact=True).wait_for()
    checks.append(
        "Admin report presents bonus subsidy and fee after subsidies separately"
    )
    g = page()
    g.goto(BASE + "/")
    g.evaluate("document.getElementById('modal_register').showModal()")
    suffix = uuid4().hex[:8]
    for selector, value in [
        ("#regFullNameInput", "Browser pending driver"),
        ("#regPhoneInput", "091" + str(int(suffix, 16)).zfill(8)[-7:]),
        ("#regEmailInput", suffix + "@pending.test"),
        ("#regPasswordInput", "Pass1234!"),
    ]:
        g.locator(selector).fill(value)
    g.locator("#regRoleSelect").select_option("DRIVER")
    g.get_by_role("button", name="Tạo tài khoản", exact=True).click()
    g.locator("#globalAuthToast").get_by_text(
        "Hồ sơ đối tác đang chờ", exact=False
    ).wait_for()
    assert g.evaluate("localStorage.getItem('labep-token')") == None
    checks.append(
        "Partner signup waits for approval without storing a token or entering driver portal"
    )
    browser.close()
assert not errors, errors
report = {"checks": checks, "page_errors": errors}
Path(os.getenv("AUDIT_BROWSER_REPORT", "browser-second-api-audit.json")).write_text(
    json.dumps(report, ensure_ascii=False, indent=2)
)
print(json.dumps(report, ensure_ascii=False, indent=2))
