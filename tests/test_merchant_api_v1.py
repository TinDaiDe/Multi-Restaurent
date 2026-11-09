"""
Kiểm thử tích hợp bộ 11 RESTful API phân hệ Nhà hàng (Merchant API v1 — STT 22 đến STT 32).
Đảm bảo tuân thủ đúng đặc tả trong sheet 'Danh sách các API' của dự án.
"""


def test_stt22_get_merchant_live_orders(client) -> None:
    """STT 22: GET /api/v1/merchant/orders — Lấy bảng đơn hàng trực tiếp."""
    res = client.get("/api/v1/merchant/orders")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["total"] >= 1
    assert isinstance(body["orders"], list)


def test_stt23_patch_merchant_order_status_accept_and_reject(client) -> None:
    """STT 23: PATCH /api/v1/merchant/orders/{order_id}/status — Nhận hoặc từ chối đơn hàng."""
    # Nhận đơn (ACCEPTED -> PREPARING)
    res_accept = client.patch(
        "/api/v1/merchant/orders/ORD-2026-101/status",
        json={"status": "ACCEPTED"},
    )
    assert res_accept.status_code == 200
    assert res_accept.json()["status"] == "PREPARING"

    # Từ chối đơn kèm lý do (REJECTED)
    res_reject = client.patch(
        "/api/v1/merchant/orders/ORD-2026-102/status",
        json={"status": "REJECTED", "reason": "Nhà hàng tạm hết nguyên liệu món cá hồi"},
    )
    assert res_reject.status_code == 200
    assert res_reject.json()["status"] == "REJECTED"
    assert "hết nguyên liệu" in res_reject.json()["reason"]


def test_stt24_post_merchant_order_ready_for_pickup(client) -> None:
    """STT 24: POST /api/v1/merchant/orders/{order_id}/ready — Hoàn tất chế biến."""
    client.patch(
        "/api/v1/merchant/orders/ORD-2026-103/status",
        json={"status": "ACCEPTED"},
    )
    res_ready = client.post("/api/v1/merchant/orders/ORD-2026-103/ready")
    assert res_ready.status_code == 200
    assert res_ready.json()["status"] == "READY_FOR_PICKUP"


def test_stt25_get_and_post_merchant_categories(client) -> None:
    """STT 25: GET/POST /api/v1/merchant/categories — Quản lý danh mục món."""
    res_get = client.get("/api/v1/merchant/categories")
    assert res_get.status_code == 200
    assert res_get.json()["total"] >= 3

    res_post = client.post(
        "/api/v1/merchant/categories",
        json={"name": "Tráng miệng Healthy", "slug": "trang-mieng-healthy"},
    )
    assert res_post.status_code == 201
    assert res_post.json()["category"]["name"] == "Tráng miệng Healthy"


def test_stt26_27_28_29_30_merchant_dishes_crud_and_availability(client) -> None:
    """STT 26, 27, 28, 29, 30: Danh sách, Thêm, Cập nhật, Bật/Tắt trạng thái và Xóa món."""
    # STT 26: GET /api/v1/merchant/dishes
    res_list = client.get("/api/v1/merchant/dishes")
    assert res_list.status_code == 200
    assert res_list.json()["total"] >= 4

    # STT 27: POST /api/v1/merchant/dishes
    res_create = client.post(
        "/api/v1/merchant/dishes",
        json={
            "name": "Salad ức gà sốt mè rang",
            "category": "Cơm chính",
            "price": 65000,
            "toppings": [{"name": "Thêm trứng luộc", "price": 8000}],
            "is_available": True,
        },
    )
    assert res_create.status_code == 201
    dish_id = res_create.json()["dish"]["id"]

    # STT 28: PUT /api/v1/merchant/dishes/{dish_id}
    res_update = client.put(
        f"/api/v1/merchant/dishes/{dish_id}",
        json={"price": 69000, "name": "Salad ức gà áp chảo sốt mè rang"},
    )
    assert res_update.status_code == 200
    assert res_update.json()["dish"]["price"] == 69000

    # STT 29: PATCH /api/v1/merchant/dishes/{dish_id}/availability
    res_avail = client.patch(
        f"/api/v1/merchant/dishes/{dish_id}/availability",
        json={"is_available": False},
    )
    assert res_avail.status_code == 200
    assert res_avail.json()["is_available"] is False

    # STT 30: DELETE /api/v1/merchant/dishes/{dish_id}
    res_delete = client.delete(f"/api/v1/merchant/dishes/{dish_id}")
    assert res_delete.status_code == 200
    assert res_delete.json()["deleted_id"] == dish_id


def test_stt31_get_and_put_merchant_profile(client) -> None:
    """STT 31: GET/PUT /api/v1/merchant/profile — Cấu hình quán & giờ mở cửa."""
    res_get = client.get("/api/v1/merchant/profile")
    assert res_get.status_code == 200
    assert res_get.json()["profile"]["restaurant_id"] == 1

    res_put = client.put(
        "/api/v1/merchant/profile",
        json={"open_time": "06:30", "close_time": "22:00", "prep_time_minutes": 12},
    )
    assert res_put.status_code == 200
    assert res_put.json()["profile"]["open_time"] == "06:30"
    assert res_put.json()["profile"]["prep_time_minutes"] == 12


def test_stt32_get_merchant_analytics_revenue(client) -> None:
    """STT 32: GET /api/v1/merchant/analytics/revenue — Thống kê doanh thu & lịch sử đơn."""
    res = client.get("/api/v1/merchant/analytics/revenue?date_filter=2026-11-06&shift=morning")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["orders_count"] == 2
    assert data["gross_revenue"] == 242000
    assert data["platform_commission"] == 36300
    assert data["net_payout"] == 205700
