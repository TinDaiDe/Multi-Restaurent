# Giao diện đang sử dụng

20 route HTML trong `Routers/Customer.py`, `Restaurant.py`, `Driver.py`, `Admin.py` dùng các trang Jinja2 và layout theo phân hệ. Các form thao tác nghiệp vụ do controller class trong `public/static/js` tạo, kiểm tra và gửi tới API.

- `layouts/base.html`: tài nguyên cục bộ, ApiClient, hai modal xác thực dùng chung.
- `components/`: điều hướng, tài khoản và ngăn giỏ.
- `customer/`, `restaurant/`, `driver/`, `admin/`: trang của từng phân hệ.
- `modals/auth/`: đăng nhập và đăng ký; các prototype modal nghiệp vụ không còn được include đã được xóa để tránh nhầm với form đang chạy.
- [Bảng nút thao tác → API](../../docs/API_UI_ACTIONS.md).

Khách hàng: desktop chỉ vùng món cuộn; chi tiết cố định và có thực đơn quán. Điện thoại/tablet dùng bottom sheet. Form size/topping lấy quy tắc từ server.
