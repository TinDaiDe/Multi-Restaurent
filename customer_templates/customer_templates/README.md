# Bộ Giao diện & Prototype 4 Phân hệ — Lá Bếp (Multi-Restaurant Food Ordering & Delivery Dispatch System)

Bộ template Jinja2 + Tailwind CSS + Vanilla JS đầy đủ cho cả **4 Actor chính** của hệ thống, bám sát 19 Use Cases (`UC-01` → `UC-19`), 24 Functional Requirements (`FR-01` → `FR-24`) và 14 Non-Functional Requirements (`NFR-01` → `NFR-14`) trong báo cáo đồ án.

## 1. Cấu trúc thư mục

```text
customer_templates/
├── preview_app.py                         # FastAPI server chạy thử toàn bộ 20 màn hình của 4 Actor
├── static/
│   ├── css/customer.css                   # Design tokens & stylesheet chủ đạo (Forest Green #146345)
│   └── js/
│       ├── customer-home.js               # Logic tìm kiếm, lọc danh mục, tùy chỉnh khẩu phần & giỏ hàng
│       └── customer-layout.js             # Điều hướng giỏ hàng dùng chung
└── templates/
    ├── layouts/
    │   ├── base.html                      # Layout gốc (Tailwind CDN + Be Vietnam Pro + CSS)
    │   ├── customer_layout.html           # Layout phân hệ Khách hàng (Customer)
    │   ├── restaurant_layout.html         # Layout phân hệ Quản lý Nhà hàng (Restaurant Portal)
    │   ├── driver_layout.html             # Layout Mobile-first phân hệ Tài xế (Driver App)
    │   └── admin_layout.html              # Layout phân hệ Quản trị viên (System Admin Portal)
    ├── components/
    │   ├── navbar.html                    # Thanh điều hướng Khách hàng
    │   ├── footer.html                    # Chân trang dùng chung
    │   ├── cart_drawer.html               # Ngăn kéo giỏ hàng nhanh (Slide-over Drawer)
    │   ├── restaurant_sidebar.html         # Header và điều hướng Quản lý Nhà hàng
    │   ├── driver_nav.html                 # Điều hướng header cho Tài xế
    │   └── admin_sidebar.html              # Header và điều hướng System Admin
    ├── modals/
    │   ├── auth/
    │   │   ├── modal_login.html           # Đăng nhập JWT & Chuyển nhanh vai trò RBAC (UC-01, NFR-10, NFR-11)
    │   │   └── modal_register.html        # Đăng ký tài khoản mới (UC-01, NFR-14)
    │   ├── customer/
    │   │   └── modal_dish_custom.html     # Tùy biến khẩu phần, topping & ghi chú món (UC-02, FR-02)
    │   ├── restaurant/
    │   │   ├── modal_dish_form.html       # Thêm/sửa món ăn & nhóm tùy chọn (UC-07, FR-07)
    │   │   └── modal_reject_order.html    # Từ chối tiếp nhận đơn hàng kèm lý do (UC-09, FR-08)
    │   ├── driver/
    │   │   └── modal_complete_delivery.html # Xác nhận hoàn tất giao hàng (UC-15, FR-16)
    │   └── admin/
    │       ├── modal_user_role.html       # Phân quyền RBAC & Duyệt/Khóa đối tác (UC-16, FR-19, FR-20)
    │       └── modal_order_intervene.html # Can thiệp xử lý đơn hàng bất thường (UC-17, FR-21)
    ├── customer/                          # ACTOR 1: CUSTOMER (7 màn hình)
    │   ├── home.html                      # Trang chủ duyệt quán & thực đơn (UC-02, FR-01)
    │   ├── restaurant_menu.html           # Thực đơn chi tiết nhà hàng (UC-02, FR-01, FR-02)
    │   ├── cart.html                      # Quản lý giỏ hàng chi tiết (UC-03, FR-03)
    │   ├── checkout.html                  # Đặt hàng & tích hợp Payment Gateway (UC-04, FR-04, FR-05)
    │   ├── tracking.html                  # Theo dõi đơn hàng thời gian thực (UC-05, FR-06, NFR-08)
    │   ├── order_history.html             # Lịch sử đơn hàng & đặt lại (UC-06)
    │   └── profile.html                   # Hồ sơ cá nhân & sổ địa chỉ (UC-01, NFR-13)
    ├── restaurant/                        # ACTOR 2: RESTAURANT MANAGER (4 màn hình)
    │   ├── orders.html                    # Bảng Kanban tiếp nhận & chế biến đơn thời gian thực (UC-09, UC-10, FR-08, FR-09)
    │   ├── menu.html                      # Quản lý thực đơn & tình trạng còn hàng (UC-07, FR-07, FR-11)
    │   ├── store_info.html                # Quản lý thông tin quán, giờ mở cửa & tọa độ (UC-08, FR-10, FR-11)
    │   └── revenue.html                   # Lịch sử đơn & báo cáo doanh thu nhà hàng (FR-12)
    ├── driver/                            # ACTOR 3: DRIVER (3 màn hình)
    │   ├── order_board.html               # Bật/tắt trực tuyến & Bảng nhận chuyến điều phối (UC-11, UC-12, FR-13, FR-14, FR-15)
    │   ├── delivery_active.html           # Bản đồ điều hướng & Cập nhật tiến trình giao hàng (UC-13, UC-15, FR-16, FR-17)
    │   └── earnings.html                  # Ví thu nhập & lịch sử chuyến giao hàng (UC-14, FR-18)
    └── admin/                             # ACTOR 4: SYSTEM ADMIN (6 màn hình)
        ├── dashboard.html                 # Báo cáo thống kê toàn sàn & chỉ số NFR (UC-19, FR-23)
        ├── users.html                     # Quản lý tài khoản, RBAC & duyệt nhà hàng/tài xế (UC-16, FR-19, FR-20)
        ├── orders_monitor.html            # Giám sát vòng đời đơn hàng & can thiệp ngoại lệ (UC-17, FR-21)
        ├── dispatch_monitor.html          # Giám sát dịch vụ điều phối tài xế (UC-18, FR-14)
        ├── billing_config.html            # Cấu hình phí giao hàng & tỷ lệ hoa hồng (FR-22)
        └── audit_logs.html                # Nhật ký hoạt động & kiểm toán bảo mật (FR-24, NFR-14)
```

## 2. Chạy thử giao diện

```bash
cd customer_templates
python preview_app.py
```

*(Hoặc chạy qua Uvicorn: `python -m uvicorn preview_app:app --reload --port 8000`)*

Truy cập các đường dẫn chính:
- **Customer:** `http://127.0.0.1:8000/` | `/restaurant/1` | `/cart` | `/checkout` | `/tracking/ORD-2026-088`
- **Restaurant Manager:** `http://127.0.0.1:8000/restaurant/orders` | `/restaurant/menu` | `/restaurant/store-info` | `/restaurant/revenue`
- **Driver:** `http://127.0.0.1:8000/driver/order-board` | `/driver/delivery-active` | `/driver/earnings`
- **System Admin:** `http://127.0.0.1:8000/admin/dashboard` | `/admin/users` | `/admin/orders-monitor` | `/admin/dispatch-monitor` | `/admin/billing-config` | `/admin/audit-logs`
