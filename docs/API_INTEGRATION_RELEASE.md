> Tài liệu nền của các đợt trước. Danh sách API/nút và thay đổi mới nhất ngày 25/11/2026 nằm trong [API_UI_ACTIONS.md](API_UI_ACTIONS.md) và [API_AUDIT_VI.md](API_AUDIT_VI.md); dùng hợp đồng hiện hành khi có khác biệt.

# API và cấu trúc bản tích hợp frontend

## API bổ sung

Các route sau đã được đăng ký và kiểm thử, không phải đề xuất:

| Method | Route | Công dụng |
|---|---|---|
| POST | /api/v1/customer/checkout/quote | Báo giá giỏ theo địa chỉ/voucher, không tạo đơn hoặc trừ lượt |
| PATCH | /api/v1/admin/users/{user_id}/role | Đổi vai trò tài khoản chưa giao dịch; tạo hồ sơ/ví tương ứng |
| GET | /api/v1/admin/orders/{order_id} | Chi tiết đơn theo quyền admin |
| GET | /api/v1/admin/orders/{order_id}/eligible-drivers | Tài xế đủ điều kiện theo đơn và ký quỹ |
| POST | /api/v1/admin/orders/{order_id}/assign-driver | Gán thủ công và giữ chỗ COD trong cùng giao dịch |
| POST | /api/v1/admin/orders/{order_id}/redispatch | Điều phối lại theo bán kính/thưởng, làm mới lời mời hợp lệ |

GET dishes/recommended có thêm `q`, `category`, `sort=popular|price|rating`, `page`, giữ `limit` hiện hữu. Response có `total`, `total_pages`, `categories`.

POST customer/orders có thêm `recipient_name`, `recipient_phone`. Các trường được lưu theo đơn và trả trong chi tiết đơn/thông tin giao cho tài xế; nếu client cũ không gửi thì dùng hồ sơ khách hàng làm mặc định.

GET reports/overview có thêm `status_counts`. GET driver/earnings trả thêm `items[].distance_km`; giao diện đọc đúng `items`, `completed_trips`, `delivered_at`.

Đã gỡ các route ghi/đọc fallback legacy `/api/restaurant/orders/simulate`, `/api/restaurant/orders/{code}/transition`, `/api/restaurant/menu/{id}/availability`, `/api/restaurant/revenue-summary`. Frontend dùng merchant v1. Không thay thất bại database bằng dữ liệu giả thành công.

Tổng hiện tại: **70 HTTP API operations, 4 WebSocket routes, 20 route trang HTML**. Danh sách chính xác: `API_ROUTES.csv`; tài liệu Swagger được sinh từ schema chạy thật.

## Các lớp chính

Frontend dùng các controller theo phân hệ và một API client chung. Backend mới thêm các service class; các service/hàm cũ được tái sử dụng để giữ quy tắc khóa đơn, ví, phí và trạng thái thống nhất. Bản sửa không tuyên bố đã chuyển toàn bộ code cũ thành class.

```mermaid
classDiagram
direction TB
class ApiClient {
  request(url, options)
  refresh()
}
class CustomerHome {
  load()
  select(id)
}
class CustomerPortal {
  cart()
  checkout()
  tracking()
  history()
  profile()
}
class MerchantPortal {
  orders()
  menu()
  profile()
  revenue()
}
class DriverPortal {
  sendGps()
  renderTrip()
  earnings()
}
class AdminPortal {
  users()
  intervene(id)
  fees()
  logs()
}
ApiClient <.. CustomerHome
ApiClient <.. CustomerPortal
ApiClient <.. MerchantPortal
ApiClient <.. DriverPortal
ApiClient <.. AdminPortal
```

| Lớp | File | Trách nhiệm |
|---|---|---|
| ApiClient, ApiError, View | public/static/js/api-client.js | HTTP, refresh một lần cho các 401 đồng thời, lỗi, escape và control chung |
| DishPicker | public/static/js/customer-layout.js | Render/chọn tùy biến từ schema và thêm/sửa cart item |
| CheckoutService | app/services/checkout.py | Preview dùng chung công thức với checkout cuối |
| AdminInterventionService | app/services/interventions.py | Role, danh sách tài xế hợp lệ, gán cuốc, điều phối lại |
| PaymentService | app/services/payments.py | Biên nhận sandbox gắn owner/method/amount/expiry và dùng một lần |
| RestaurantConnectionManager | Routers/Restaurant.py | Broadcast theo restaurant_id sau xác thực WS |

## Quy tắc giao dịch được giữ

- Giá món/topping/phí/discount lấy lại ở máy chủ; không tin giá do client gửi.
- Preview không tiêu voucher hoặc biên nhận. Đặt đơn cuối kiểm tra lại trong transaction.
- Ví nội bộ bị trừ đúng một lần khi tạo đơn; request tiếp theo khi giỏ đã xóa không tạo thanh toán lặp.
- Gán tài xế khóa theo thứ tự của nghiệp vụ nhận cuốc và dùng lại kiểm tra online, GPS, đơn đang chạy, khoảng cách và khả dụng COD.
- Giải phóng ký quỹ vẫn giữ R_saved để đối soát lịch sử. Nạp/rút/giải phóng giữ chỗ cập nhật quyền COD theo số dư khả dụng.
- Đổi role bị từ chối với admin, chính actor hoặc tài khoản có giao dịch/tiền; không làm sai loại chủ sở hữu ví của người dùng có lịch sử.
- Một biên nhận sandbox phải xác minh đúng người/phương thức/số tiền/thời hạn; token giả hoặc dùng lại bị từ chối và giữ nguyên giỏ.

## Phạm vi được lược bỏ rõ ràng

Không còn control chat chưa có backend, số liệu uptime/P95/matching giả, lịch chuyển khoản T+1/hằng tuần hoặc nút mô phỏng GPS/đơn vào dữ liệu live. Không có tích hợp VNPAY/MOMO/ngân hàng thật trong bản này. Chi tiết chạy và các cờ sandbox nằm trong `README.md` ở thư mục gốc.
