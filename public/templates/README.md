templates/
│
├── layouts/                     # Khung giao diện dùng chung (kế thừa Jinja2)
│   ├── base.html                # Khung sườn tổng (HTML5, link CSS/JS cơ bản)
│   ├── customer_layout.html     # Kế thừa base: có Navbar khách, giỏ hàng drawer, footer
│   ├── merchant_layout.html     # Kế thừa base: có Sidebar nhà hàng, thanh trạng thái quán
│   ├── driver_layout.html       # Kế thừa base: tối ưu màn hình điện thoại (mobile viewport)
│   └── admin_layout.html        # Kế thừa base: giao diện Dashboard, sidebar quản trị
│
├── components/                  # Các khối nhỏ nhúng vào layout hoặc gọi động
│   ├── navbar.html
│   ├── footer.html
│   └── cart_drawer.html         # Ngăn kéo giỏ hàng của khách
│
├── modals/                      # Gom toàn bộ các Pop-up/Modal được gọi qua request
│   ├── auth/                    # Modal đăng nhập / đăng ký
│   │   ├── modal_login.html
│   │   └── modal_register.html
│   ├── customer/
│   │   └── modal_dish_custom.html # Pop-up tùy biến món ăn (topping, size)
│   ├── merchant/
│   │   └── modal_edit_dish.html   # Pop-up thêm/sửa món ăn
│   └── admin/
│       └── modal_audit_log.html   # Pop-up soi nhật ký đơn hàng bất thường
│
├── auth/                        # Nếu Bệ hạ làm trang Login/Register độc lập thay vì modal
│   ├── login.html
│   └── register.html
│
├── customer/                    # Toàn bộ trang của Khách hàng
│   ├── home.html                # Trang chủ, tìm kiếm quán (mục 4)
│   ├── restaurant_menu.html     # Xem thực đơn nhà hàng (mục 5)
│   ├── checkout.html            # Thanh toán / đặt hàng (mục 7)
│   ├── tracking.html            # Theo dõi trạng thái đơn (mục 8)
│   ├── order_history.html       # Lịch sử đơn (mục 9)
│   └── profile.html             # Hồ sơ cá nhân (mục 3)
│
├── merchant/                    # Toàn bộ trang của Đối tác Nhà hàng
│   ├── orders_board.html        # Bảng nhận/xử lý đơn (mục 10)
│   ├── menu_management.html     # Quản lý thực đơn (mục 11)
│   ├── store_profile.html       # Giờ mở cửa, vị trí quán (mục 12)
│   └── revenue_history.html     # Doanh thu & lịch sử (mục 13)
│
├── driver/                      # Toàn bộ trang của Tài xế
│   ├── board.html               # Bảng nhận cuốc / bật sẵn sàng (mục 14)
│   ├── active_trip.html         # Chuyến đang giao, map (mục 15)
│   └── earnings.html            # Thu nhập & lịch sử cuốc (mục 16)
│
└── admin/                       # Toàn bộ trang của Quản trị viên
    ├── users.html               # Duyệt/khóa tài khoản, đối tác (mục 17)
    ├── order_monitor.html       # Giám sát đơn bất thường (mục 18)
    ├── dispatch_monitor.html    # Giám sát điều phối tài xế (mục 19)
    ├── reports.html             # Thống kê toàn sàn (mục 20)
    └── fee_settings.html        # Cấu hình phí ship & hoa hồng (mục 21)