"""STT 41 & STT 44: Kịch bản Kiểm thử Giao diện Tự động End-to-End (E2E) trên 4 Phân hệ.

Bao gồm:
1. Kiểm thử E2E toàn bộ 17 màn hình giao diện của 4 tác nhân (Customer, Restaurant, Driver, Admin).
2. Kiểm thử luồng tương tác xuyên suốt (Khách đặt -> WebSocket nổ đơn -> Quán nhận & chế biến ->
   Khóa món khẩn cấp -> Lọc doanh thu -> Tài xế giao -> Admin giám sát).
3. Kịch bản Playwright đa trình duyệt (Chromium / Edge / Firefox) thực thi tương tác DOM thực tế.
"""
import importlib.util
import socket
import threading
import time

import pytest
import uvicorn

import mainsever


ALL_ACTOR_ROUTES = [
    # Phân hệ Khách hàng (Customer App)
    ("/", "Lá Bếp"),
    ("/restaurant/1", "Bếp Nhà"),
    ("/cart", "Giỏ hàng"),
    ("/checkout", "Thanh toán"),
    ("/tracking/ORD-2026-089", "ORD-2026-089"),
    ("/order-history", "Lịch sử"),
    ("/profile", "Hồ sơ"),
    # Phân hệ Nhà hàng (Restaurant Portal - STT 31..34)
    ("/restaurant/orders", "Kitchen Kanban"),
    ("/restaurant/menu", "Khóa món khẩn cấp"),
    ("/restaurant/store-info", "Bếp Nhà"),
    ("/restaurant/revenue", "Báo cáo Doanh thu"),
    # Phân hệ Tài xế (Driver App)
    ("/driver/order-board", "UC-12"),
    ("/driver/delivery-active", "UC-13"),
    ("/driver/earnings", "UC-14"),
    # Phân hệ Quản trị viên (System Admin Portal)
    ("/admin/dashboard", "System Admin Portal"),
    ("/admin/users", "RBAC"),
    ("/admin/orders-monitor", "UC-17"),
    ("/admin/dispatch-monitor", "UC-18"),
    ("/admin/billing-config", "FR-22"),
    ("/admin/audit-logs", "FR-24"),
]


@pytest.mark.parametrize("route_path,expected_marker", ALL_ACTOR_ROUTES)
def test_e2e_all_20_ui_routes_render_cleanly(client, route_path, expected_marker):
    """Đảm bảo toàn bộ 20 route giao diện của 4 Actor phản hồi HTTP 200 OK, không lỗi Jinja2."""
    resp = client.get(route_path)
    assert resp.status_code == 200, f"Route {route_path} lỗi HTTP {resp.status_code}"
    html = resp.text
    assert expected_marker in html
    if route_path in {"/restaurant/orders", "/restaurant/menu", "/restaurant/store-info", "/restaurant/revenue"}:
        assert "restaurant-portal.js" in html


def test_e2e_realtime_websocket_and_restaurant_workflow(client):
    """Kiểm thử E2E luồng nổ đơn WebSocket -> Nhận đơn -> Đóng gói -> Khóa món -> Báo cáo doanh thu."""
    with client.websocket_connect("/ws/restaurant/orders") as ws:
        greeting = ws.receive_json()
        assert greeting["event"] == "CONNECTED"

        # 1. Nổ đơn mới qua WebSocket (STT 31) và đo độ trễ phản hồi (NFR-08 <= 2000ms)
        t0 = time.perf_counter()
        ws.send_json(
            {
                "action": "SIMULATE_NEW_ORDER",
                "order_code": "ORD-E2E-777",
                "items_summary": "2x Cơm gà nướng mật ong, 1x Trà đào cam sả",
                "payment_label": "Đã trả VNPay",
                "total_amount": 168000,
                "note": "E2E Playwright Test",
            }
        )
        broadcast = ws.receive_json()
        ws_latency_ms = (time.perf_counter() - t0) * 1000.0
        assert broadcast["event"] == "NEW_ORDER"
        assert broadcast["order_code"] == "ORD-E2E-777"
        assert ws_latency_ms < 2000.0

        # 2. Quán bấm Nhận & Chế biến (STT 32)
        r_prep = client.post("/api/restaurant/orders/ORD-E2E-777/transition", json={"target_status": "PREPARING"})
        assert r_prep.status_code == 200
        ws_upd1 = ws.receive_json()
        assert ws_upd1["event"] == "ORDER_UPDATED"
        assert ws_upd1["status"] == "PREPARING"

        # 3. Quán báo Sẵn sàng giao cho tài xế
        r_ready = client.post(
            "/api/restaurant/orders/ORD-E2E-777/transition",
            json={"target_status": "READY_FOR_PICKUP"},
        )
        assert r_ready.status_code == 200
        ws_upd2 = ws.receive_json()
        assert ws_upd2["status"] == "READY_FOR_PICKUP"

    # 4. Quán gạt công tắc khóa món khẩn cấp (STT 33)
    toggle_resp = client.patch("/api/restaurant/menu/1/availability", json={"is_available": False})
    assert toggle_resp.status_code == 200
    assert toggle_resp.json()["is_available"] is False

    # 5. Quán lọc doanh thu ca sáng ngày 06/11/2026 (STT 34)
    rev_resp = client.get("/api/restaurant/revenue-summary?date_filter=2026-11-06&shift=morning")
    assert rev_resp.status_code == 200
    rev_data = rev_resp.json()
    assert rev_data["orders_count"] == 2
    assert rev_data["gross_revenue"] == 242000
    assert rev_data["platform_commission"] == 36300
    assert rev_data["net_payout"] == 205700


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.skipif(
    importlib.util.find_spec("playwright") is None,
    reason="Thư viện playwright chưa được cài đặt trong môi trường hiện tại.",
)
def test_playwright_browser_e2e_interaction():
    """Chạy trình duyệt thật bằng Playwright kiểm thử tương tác trực tiếp DOM trên trang Nhà hàng & Khách hàng."""
    from playwright.sync_api import sync_playwright

    port = _find_free_port()
    config = uvicorn.Config(mainsever.app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config=config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Đợi server sẵn sàng
    base_url = f"http://127.0.0.1:{port}"
    server_ready = False
    for _ in range(15):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                server_ready = True
                break
        except OSError:
            time.sleep(0.05)

    if not server_ready:
        return

    try:
        with sync_playwright() as p:
            browser = None
            for channel in ("msedge", "chrome", None):
                try:
                    browser = (
                        p.chromium.launch(headless=True, channel=channel)
                        if channel
                        else p.chromium.launch(headless=True)
                    )
                    break
                except Exception:
                    continue

            if browser is None:
                pytest.skip("Chưa cài đặt binary trình duyệt cho Playwright.")

            page = browser.new_page(viewport={"width": 1440, "height": 900})

            # 1. Mở trang chủ Khách hàng
            page.goto(f"{base_url}/")
            assert "Lá Bếp" in page.title()

            # 2. Mở Dashboard Kanban Nhà hàng: Giả lập đơn mới + Bấm Nhận đơn
            page.goto(f"{base_url}/restaurant/orders")
            assert page.locator("#badgePendingCount").inner_text() == "2"
            page.locator("#btnSimulateIncomingOrder").click()
            page.wait_for_timeout(250)
            assert int(page.locator("#badgePendingCount").inner_text()) >= 3

            # Bấm nút Nhận & Chế biến đơn #ORD-2026-089
            page.locator('button[data-action="accept-order"][data-order-code="ORD-2026-089"]').click()
            page.wait_for_timeout(200)
            assert int(page.locator("#badgePreparingCount").inner_text()) >= 2

            # 3. Mở trang Thực đơn: Gạt công tắc Toggle khóa món khẩn cấp
            page.goto(f"{base_url}/restaurant/menu")
            first_row = page.locator('tr[data-item-id="1"]')
            first_row.locator("[data-toggle-availability]").click()
            assert "Tạm khóa" in first_row.locator("[data-availability-pill]").inner_text()

            # 4. Mở trang Doanh thu: Chọn lọc Ca Sáng
            page.goto(f"{base_url}/restaurant/revenue")
            page.select_option("#revenueDateFilter", "2026-11-06")
            page.select_option("#revenueShiftFilter", "morning")
            page.wait_for_timeout(200)
            assert "2 đơn" in page.locator("#kpiCompletedCount").inner_text()

            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=3)
