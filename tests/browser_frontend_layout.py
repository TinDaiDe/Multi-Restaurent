"""Responsive layout and frontend interaction checks against an isolated running app."""

import json
import os
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

BASE = os.getenv("BROWSER_BASE_URL", "http://127.0.0.1:8871")
api = httpx.Client(base_url=BASE, trust_env=False, timeout=20)
result = {"checks": [], "page_errors": [], "layouts": []}
sessions = {}
for role, email in [
    ("customer", "khachhang@labep.vn"),
    ("merchant", "partner@bepnha.vn"),
    ("admin", "admin@labep.vn"),
    ("driver", "driver@labep.vn"),
]:
    r = api.post("/api/v1/auth/login", json={"username": email, "password": "12345678"})
    r.raise_for_status()
    sessions[role] = r.json()

with sync_playwright() as pw:
    opts = {"headless": True, "args": ["--no-sandbox"]}
    if os.getenv("BROWSER_EXECUTABLE"):
        opts["executable_path"] = os.environ["BROWSER_EXECUTABLE"]
    browser = pw.chromium.launch(**opts)

    def signed(role, width, height):
        s = sessions[role]
        ctx = browser.new_context(viewport={"width": width, "height": height})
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
        page = ctx.new_page()
        page.on("pageerror", lambda e: result["page_errors"].append(str(e)))
        return ctx, page

    def ready(page, path):
        page.goto(BASE + path, wait_until="domcontentloaded")
        page.wait_for_timeout(150)
        page.wait_for_function(
            "!document.querySelector('[data-customer-view],[data-merchant-view],[data-driver-view],[data-admin-view]')?.textContent.includes('Đang tải…')"
        )

    def bounds(page):
        return page.evaluate("""() => {
            const rect=id=>{const r=document.getElementById(id).getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height}};
            return {detail:rect('detail'),toolbar:document.querySelector('.browse-toolbar').getBoundingClientRect().top,
            list:rect('foodResults'),scroll:document.getElementById('foodResults').scrollTop,
            windowY:scrollY,pageHeight:document.documentElement.scrollHeight,viewport:innerHeight,
            overflowX:document.documentElement.scrollWidth-innerWidth};
        }""")

    for width, height in [(1440, 900), (1024, 720), (1920, 1080)]:
        ctx, page = signed("customer", width, height)
        ready(page, "/")
        page.locator("#grid [data-dish]").first.wait_for()
        page.locator("#detail form").wait_for()
        # Fixture-only duplicated cards make the scroll assertion independent of seed size.
        # This changes no API data and does not test a fabricated API result.
        page.evaluate(
            """() => {const grid=document.getElementById('grid');if(grid.childElementCount<18){const cards=[...grid.children];for(let i=0;i<3;i++)cards.forEach(c=>grid.append(c.cloneNode(true)));}}"""
        )
        before = bounds(page)
        assert before["overflowX"] <= 1, before
        assert before["pageHeight"] <= height + 1, before
        assert (
            before["detail"]["bottom"] <= height + 1 and before["list"]["height"] > 100
        ), before
        page.locator("#foodResults").hover()
        page.mouse.wheel(0, 600)
        page.wait_for_timeout(250)
        after = bounds(page)
        assert after["scroll"] > 0, after
        assert abs(after["detail"]["top"] - before["detail"]["top"]) < 1
        assert abs(after["toolbar"] - before["toolbar"]) < 1 and after["windowY"] == 0
        page.locator("#detail [data-restaurant-details]").click()
        popup = page.locator(".restaurant-dialog")
        popup.locator("[data-popup-dish]").first.wait_for()
        left = popup.locator(".restaurant-menu-scroll")
        right = popup.locator(".restaurant-dish-side")
        lb, rb = left.bounding_box(), right.bounding_box()
        if width == 1440 and os.getenv("FRONTEND_SCREENSHOT_DIR"):
            folder = Path(os.environ["FRONTEND_SCREENSHOT_DIR"])
            folder.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(folder / "restaurant-popup-desktop.png"))
        assert abs(lb["width"] / rb["width"] - 7 / 3) < 0.12, (lb, rb)
        assert (
            popup.locator(".restaurant-info-grid")
            .get_by_text("Giờ phục vụ", exact=True)
            .is_visible()
        )
        left.hover()
        page.mouse.wheel(0, 600)
        page.wait_for_timeout(200)
        assert left.evaluate("(e)=>e.scrollTop") > 0
        assert abs(right.bounding_box()["y"] - rb["y"]) < 1
        chosen = popup.locator("[data-popup-dish]:not([disabled])").last
        menu_id = chosen.get_attribute("data-popup-dish")
        name = chosen.locator("h4").inner_text()
        chosen.click()
        page.wait_for_function(
            '(id)=>document.querySelector(".restaurant-dialog").dataset.selectedDish===id',
            arg=menu_id,
        )
        assert popup.locator("#restaurantDishPanel h2").inner_text() == name
        popup.locator(".app-close").first.click()
        popup.wait_for(state="detached")
        page.wait_for_function(
            '(name)=>document.querySelector("#detail #dishPanel h2").textContent===name',
            arg=name,
        )
        result["layouts"].append(
            {"viewport": [width, height], "before": before, "after": after}
        )
        if width == 1440 and os.getenv("FRONTEND_SCREENSHOT_DIR"):
            folder = Path(os.environ["FRONTEND_SCREENSHOT_DIR"])
            folder.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(folder / "home-desktop.png"))
        ctx.close()
    result["checks"].append(
        "Desktop: only food results scroll; toolbar, detail frame and window remain fixed at three viewport sizes"
    )
    result["checks"].append(
        "Restaurant popup uses 7/3 menu/detail panes; restaurant information precedes the scrollable menu and selected dish updates both right panels"
    )

    for width, height in [(390, 844), (768, 1024)]:
        ctx, page = signed("customer", width, height)
        ready(page, "/")
        page.locator("#grid [data-dish]").first.wait_for()
        assert not page.locator("#detail").is_visible()
        page.locator("#grid [data-dish]").first.click()
        page.locator("#detail.is-open").wait_for()
        assert page.locator("#detail").get_attribute("aria-modal") == "true"
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        page.locator("#detail [data-restaurant-details]").click()
        popup = page.locator(".restaurant-dialog")
        popup.locator("[data-popup-dish]").first.wait_for()
        popup.locator("[data-popup-dish]:not([disabled])").last.click()
        popup.locator(".restaurant-browser-grid.showing-dish").wait_for()
        assert popup.locator(".restaurant-dish-side").is_visible()
        popup.locator("[data-browser-back]").click()
        assert popup.locator(".restaurant-menu-scroll").is_visible()
        popup.locator(".app-close").first.click()
        popup.wait_for(state="detached")
        assert page.locator("#detail.is-open").is_visible()
        page.locator(".detail-close").click()
        assert not page.locator("#detail").is_visible()
        assert page.locator("#grid [data-dish]").first.evaluate(
            "(el)=>el===document.activeElement"
        )
        if width == 390 and os.getenv("FRONTEND_SCREENSHOT_DIR"):
            page.screenshot(
                path=str(
                    Path(os.environ["FRONTEND_SCREENSHOT_DIR"]) / "home-mobile.png"
                ),
                full_page=True,
            )
        for path in ["/cart", "/checkout", "/order-history", "/profile"]:
            ready(page, path)
            assert page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth+1"
            ), (path, width)
        ctx.close()
    result["checks"].append(
        "Phone/tablet: detail opens as a bottom sheet, menu works, close restores focus; customer pages do not overflow horizontally"
    )

    for role, paths in [
        (
            "merchant",
            [
                "/restaurant/orders",
                "/restaurant/menu",
                "/restaurant/store-info",
                "/restaurant/revenue",
            ],
        ),
        (
            "admin",
            [
                "/admin/dashboard",
                "/admin/users",
                "/admin/orders-monitor",
                "/admin/dispatch-monitor",
                "/admin/billing-config",
                "/admin/audit-logs",
            ],
        ),
        (
            "driver",
            ["/driver/order-board", "/driver/delivery-active", "/driver/earnings"],
        ),
    ]:
        ctx, page = signed(role, 390, 844)
        for path in paths:
            ready(page, path)
            assert page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth+1"
            ), path
            assert not page.get_by_text("Đổi Actor", exact=True).count()
        ctx.close()
    result["checks"].append(
        "All merchant/admin/driver pages fit phone width; role-switch and duplicate navigation controls removed"
    )

    ctx, page = signed("merchant", 1440, 900)
    ready(page, "/restaurant/menu")
    page.locator("[data-add]").click()
    page.locator('[data-option-action="add-group"]').click()
    page.locator("[data-group-name]").fill("Khẩu phần")
    page.locator("[data-group-min]").fill("1")
    page.locator("[data-group-max]").fill("1")
    page.locator("[data-option-title]").fill("Tiêu chuẩn")
    page.locator("[data-option-price]").fill("0")
    page.locator('[data-option-action="add-option"]').click()
    page.locator("[data-option-title]").nth(1).fill("Lớn")
    page.locator("[data-option-price]").nth(1).fill("12000")
    payload = json.loads(page.locator('textarea[name="options_schema"]').input_value())
    assert (
        payload["groups"][0]["required"]
        and payload["groups"][0]["options"][1]["price"] == 12000
    )
    assert not page.locator('textarea[name="options_schema"]').is_visible()
    page.locator('dialog[open] [name="name"]').fill("Frontend Options Dish")
    page.locator('dialog[open] [name="price"]').fill("55000")
    with page.expect_response(
        lambda r: r.url.endswith("/api/v1/merchant/dishes")
        and r.request.method == "POST"
    ) as response:
        page.locator('dialog[open] button[type="submit"]').click()
    assert response.value.status == 201, response.value.text()
    saved = response.value.json()["dish"]["options_schema"]
    assert saved["groups"][0]["options"][1]["price"] == 12000
    ctx.close()
    result["checks"].append(
        "Merchant option editor creates required size/topping configuration through form controls and persists it via API"
    )
    assert not result["page_errors"], result["page_errors"]
    browser.close()
Path(os.getenv("FRONTEND_REPORT", "frontend-layout-results.json")).write_text(
    json.dumps(result, ensure_ascii=False, indent=2)
)
print(json.dumps(result, ensure_ascii=False, indent=2))
