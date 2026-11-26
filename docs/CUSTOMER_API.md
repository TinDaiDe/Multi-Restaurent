> Tài liệu nền của các đợt trước. Danh sách API/nút và thay đổi mới nhất ngày 25/11/2026 nằm trong [API_UI_ACTIONS.md](API_UI_ACTIONS.md) và [API_AUDIT_VI.md](API_AUDIT_VI.md); dùng hợp đồng hiện hành khi có khác biệt.

# API khách hàng

Base URL: `http://127.0.0.1:8000`. Swagger ở `/docs`. Tiền tệ VND; các trường số tiền là số JSON. Tọa độ dùng độ thập phân WGS84, thời gian ISO 8601 có múi giờ.

## Xác thực

Bốn API danh mục công khai: món đề xuất, quán nổi bật, thực đơn và chi tiết món. Các API khác cần header:

```http
Authorization: Bearer <token>
```

Chưa có chức năng đăng nhập trong dự án gốc. Bản này cung cấp token HMAC có hạn sử dụng, kiểm tra chữ ký bằng `AUTH_SECRET`, kiểm tra `role=CUSTOMER` và `status=ACTIVE` từ DB. Đây không phải JWT. Token được cấp bằng `python scripts/issue_customer_token.py 4` (hết hạn sau 1 giờ; `--ttl` tối đa 86400 giây). Sau này module đăng nhập có thể gọi `issue_token()` sau khi xác minh mật khẩu, hoặc thay dependency `current_customer` bằng hệ thống xác thực chung.

Không dùng header `X-Customer-ID`, không truyền customer_id trong body, không mặc định tất cả request là khách số 4. Token không hợp lệ/hết hạn trả 401; tài khoản sai vai trò hoặc bị khóa trả 403. Đơn/chi tiết giỏ không thuộc khách hiện tại trả 404.

## Danh sách endpoint

| Method | Path | Nội dung |
|---|---|---|
| GET | `/api/v1/customer/dishes/recommended` | Món còn bán của quán đang mở; ưu tiên gần, sau đó bán chạy và đánh giá |
| GET | `/api/v1/customer/restaurants/featured` | Quán hoạt động, sao, khoảng cách và thời gian giao dự kiến |
| GET | `/api/v1/customer/restaurants/{restaurant_id}/menu` | Thông tin quán và danh mục món đang hoạt động, gồm món tạm hết |
| GET | `/api/v1/customer/dishes/{dish_id}` | Chi tiết món và `options_schema` cho popup |
| GET | `/api/v1/customer/cart` | Các dòng giỏ, tạm tính và phí giao dự kiến |
| POST | `/api/v1/customer/cart/items` | Thêm dòng món, trả 201 và `item_id` |
| PUT | `/api/v1/customer/cart/items/{item_id}` | Cập nhật các trường được gửi |
| DELETE | `/api/v1/customer/cart/items/{item_id}` | Xóa một dòng của khách hiện tại |
| DELETE | `/api/v1/customer/cart` | Xóa toàn bộ giỏ của khách hiện tại |
| POST | `/api/v1/customer/orders` | Tạo đơn COD, giao dịch thanh toán và phiên giao hàng; trả 201 |
| GET | `/api/v1/customer/orders/{order_id}/tracking` | Trạng thái và tọa độ tài xế trong DB |
| WS | `/ws/orders/{order_id}/tracking` | Gửi snapshot trạng thái/GPS mới mỗi khoảng 2 giây |
| GET | `/api/v1/customer/orders` | Lịch sử, phân trang/lọc trạng thái |
| GET | `/api/v1/customer/orders/{order_id}` | Món đã chốt, tùy chọn và thông tin thanh toán |
| GET | `/api/v1/customer/profile` | Họ tên, email, điện thoại, avatar, địa chỉ |
| PUT | `/api/v1/customer/profile` | Sửa hồ sơ và sổ địa chỉ |

`restaurant_id`, `dish_id`, `item_id`, `order_id` là ID số trong database; `order_code` là mã hiển thị. Route `/dishes/recommended` được khai báo trước `/dishes/{dish_id}`.

## Trang chủ và thực đơn

Hai API trang chủ nhận `limit` (1–100, mặc định 20), `latitude`, `longitude`. Phải gửi cả hai tọa độ hoặc bỏ cả hai. Khi có tọa độ, chỉ trả quán/món nằm trong bán kính giao hàng của quán; khoảng cách là đường chim bay. Khi thiếu tọa độ, `distance_km`, `estimated_delivery_minutes` và `within_delivery_radius` trả `null`.

```http
GET /api/v1/customer/dishes/recommended?latitude=10.778921&longitude=106.691405&limit=10
GET /api/v1/customer/restaurants/featured?latitude=10.778921&longitude=106.691405
```

Danh sách nằm trong `items`. Món đề xuất có `sold_quantity` (tổng số lượng đã bán trong đơn `COMPLETED`) và metadata `strategy`. Không có lịch sử bán thì xếp theo sao và ID để kết quả ổn định. Chưa có mô hình cá nhân hóa học máy.

Thực đơn trả `{restaurant, categories:[{id,name,description,dishes:[]}]}`. Chi tiết món có `price` là giá áp dụng và `options_schema.groups` đúng theo dữ liệu seed. Ví dụ nhóm “Khẩu phần” chứa “Vừa”, “Lớn”; nhóm topping chứa “Trứng ốp la”.

## Giỏ hàng

Thêm món gà mẫu, khẩu phần lớn, thêm trứng:

```json
{
  "dish_id": 1,
  "quantity": 2,
  "selected_toppings": [
    {"group": "Khẩu phần", "option": "Lớn"},
    {"group": "Topping thêm", "option": "Trứng ốp la"}
  ],
  "note": "Ít cay"
}
```

`selected_toppings` bao gồm mọi lựa chọn: size/loại cơm/đá/đường/topping. Lấy tên nhóm và lựa chọn chính xác từ API chi tiết món. Client không gửi giá. Server kiểm tra lựa chọn thuộc món, chống trùng và cộng phụ thu từ DB. Nhóm bắt buộc mặc định chọn đúng một; nhóm tùy chọn mặc định chọn tối đa số lựa chọn có sẵn. Nếu cấu hình nhóm có `min_select`/`max_select`, dùng các giới hạn đó.

Số lượng là số nguyên 1–99, ghi chú tối đa 255 ký tự. POST tạo một dòng mới, không tự gộp những món giống nhau. Response:

```json
{
  "item_id": 1,
  "cart": {
    "restaurant_id": 1,
    "items": [{"id": 1, "dish_id": 1, "name": "Cơm gà nướng mật ong", "quantity": 2,
               "unit_price": 52000, "options_surcharge": 25000, "line_total": 154000,
               "selected_toppings": [{"group": "Khẩu phần", "option": "Lớn", "price": 15000},
                                     {"group": "Topping thêm", "option": "Trứng ốp la", "price": 10000}],
               "note": "Ít cay", "image_url": null, "issues": []}],
    "subtotal": 154000,
    "estimated_delivery_fee": 15000,
    "estimated_total": 169000,
    "distance_km": null,
    "within_delivery_radius": null,
    "shipping_is_estimate": true,
    "currency": "VND",
    "can_checkout": true
  }
}
```

Giỏ chỉ chứa món của một quán. Thêm món quán khác trả 409; frontend hỏi người dùng rồi gọi DELETE giỏ trước khi thêm lại. Dữ liệu giỏ được lưu DB, không mất khi khởi động lại server.

PUT cho phép một hoặc nhiều trường `quantity`, `selected_toppings`, `note`. Ví dụ `{"quantity":1}` giữ nguyên topping/ghi chú. Gửi `selected_toppings` sẽ thay toàn bộ lựa chọn; gửi `note:""` để xóa ghi chú. Không nhận `null`, body rỗng hoặc số lượng 0; muốn xóa dòng hãy dùng DELETE.

GET giỏ nhận thêm cặp tọa độ như API trang chủ. Phí mặc định: 15.000đ cho 2km đầu, thêm 5.000đ cho mỗi km tiếp theo được làm tròn lên. Các giá trị và phụ phí đêm nay lấy từ cấu hình admin `/api/v1/admin/settings/fees`; khi thiếu tọa độ dùng phí cơ sở và phụ phí giờ hiện tại để ước tính. Giỏ rỗng có tổng/phí 0. Nếu món đã hết hoặc tùy chọn đã thay đổi, dòng món vẫn hiển thị kèm `issues`; `can_checkout=false` và tổng tiền `null` đến khi người dùng sửa/xóa dòng.

## Tạo đơn

```json
{
  "delivery_address": {
    "address": "124 Nguyễn Thị Minh Khai, Quận 3, TP.HCM",
    "latitude": 10.778921,
    "longitude": 106.691405
  },
  "payment_method": "COD",
  "voucher_code": "DEMO10",
  "note": "Gọi khi đến"
}
```

Có thể bỏ `voucher_code` hoặc gửi `null`. `DEMO10` được thêm khi chạy `--seed`: giảm 10% tiền món, tối thiểu 50.000đ, tối đa giảm 30.000đ, tổng cộng 100 lượt. DB kiểm soát hiệu lực/ngày hết hạn/lượt dùng, khóa bản ghi voucher khi chốt để tránh dùng vượt giới hạn.

`delivery_address` cũng nhận chuỗi nếu trùng một địa chỉ đã lưu trong hồ sơ. Nếu là địa chỉ mới dạng chuỗi, phải kèm `delivery_latitude` và `delivery_longitude` ở body. Không có geocoding tự động; server không tự gán tọa độ quán cho địa chỉ khách.

Server kiểm tra lại tình trạng món, tùy chọn, giá mới nhất, nhà hàng đang mở và bán kính giao hàng. Công thức:

`line_total = (giá món hiện tại + phụ thu lựa chọn) × số lượng`

`total_amount = subtotal + delivery_fee − discount_amount`

Trong cùng một transaction: tạo Order + OrderItem + Payment + Delivery, tăng lượt voucher và xóa giỏ. Lỗi giữa chừng rollback toàn bộ; giỏ được giữ lại. Các thao tác ghi giỏ/đơn của cùng tài khoản dùng khóa hàng user, tránh hai request chốt trùng một giỏ. Retry sau khi đơn đã tạo thành công gặp giỏ rỗng sẽ trả 409; chưa có cơ chế Idempotency-Key để trả lại response cũ.

Response chứa chi tiết đơn và `payments`; COD luôn khởi tạo `UNPAID`. `VNPAY`, `MOMO`, `WALLET` hiện trả 501 và giữ giỏ vì dự án chưa có gateway/callback/ví thanh toán. Không tự đánh dấu PAID hoặc tạo URL thanh toán giả. Phần invoice trong API là dữ liệu thanh toán, chưa phải hóa đơn điện tử hay file PDF.

Giá, tên và tùy chọn được chụp tại lúc đặt hàng. Chi tiết đơn cũ không thay đổi khi thực đơn đổi giá/tên.

## Lịch sử và trạng thái

```http
GET /api/v1/customer/orders?page=1&page_size=20&status=DELIVERED
```

`page>=1`, `page_size=1..100`. Response: `{items,page,page_size,total,total_pages}`; sắp mới nhất trước. Bỏ `status` để xem tất cả. Nhận trạng thái nhóm bên dưới hoặc trạng thái chi tiết trong enum DB.

| `status` gửi cho khách | `internal_status` trong database |
|---|---|
| PENDING | PENDING_CONFIRMATION, CONFIRMED |
| COOKING | PREPARING, READY_FOR_PICKUP, WAITING_FOR_DRIVER |
| DELIVERING | PICKED_UP, DELIVERING |
| DELIVERED | COMPLETED |
| CANCELLED | CANCELLED, REJECTED |

Chi tiết đơn và theo dõi đều kiểm tra chủ sở hữu. Khi chưa có tài xế, `driver=null`. Khi chưa có GPS, tọa độ `null`, `location_available=false`. Đơn đã kết thúc không trả tọa độ trực tiếp của tài xế để tránh theo dõi các chuyến sau.

## WebSocket theo dõi

Trình duyệt gửi token ở frame JSON đầu tiên trong 10 giây, không đặt token trong URL. Ví dụ sau khi đã có token và order ID:

```javascript
const token = "TOKEN_VUA_CAP";
const orderId = 3;
const scheme = location.protocol === "https:" ? "wss" : "ws";
const ws = new WebSocket(`${scheme}://${location.host}/ws/orders/${orderId}/tracking`);
ws.onopen = () => ws.send(JSON.stringify({token}));
ws.onmessage = ({data}) => {
  const update = JSON.parse(data);
  console.log(update.status, update.driver?.latitude, update.driver?.longitude);
};
ws.onclose = ({code}) => console.log("Tracking closed:", code);
```

Mỗi khoảng 2 giây đọc snapshot mới từ database, gửi `{event:"TRACKING_UPDATED", ...}` cùng các trường của GET tracking. Kiểm tra lại token/quyền mỗi lần lấy snapshot. DB session không bị giữ trong thời gian chờ. Đơn kết thúc được gửi một snapshot cuối rồi đóng code 1000. Token sai/hết hạn đóng 4401, sai quyền tài khoản 4403, đơn không thuộc khách/không tồn tại 4404.

Đây là kênh nhận dữ liệu, không nhận tọa độ do khách gửi. Để bản đồ di chuyển, backend tài xế/điều phối cần cập nhật `drivers.current_latitude`, `current_longitude`, `last_active_at`, và gán `orders.driver_id`. API tài xế `POST /api/v1/driver/location` cập nhật các cột GPS này. Nhận cuốc và cập nhật bước giao cũng ghi cùng DB; xem `DRIVER_ADMIN_API.md`. Không tạo tọa độ di chuyển giả trong tracking. Khi chuyển trạng thái đơn, module phụ trách cũng phải cập nhật DB `orders.status`.

## Hồ sơ

```json
{
  "full_name": "Nguyễn Văn A",
  "phone": "0901234567",
  "avatar_url": "/static/images/avatar.jpg",
  "addresses": [
    {"label": "Nhà", "address": "124 Nguyễn Thị Minh Khai, Quận 3",
     "latitude": 10.778921, "longitude": 106.691405, "is_default": true}
  ]
}
```

PUT cập nhật trường được gửi; không sửa email/role/status qua API này. `avatar_url` nhận HTTP(S), `/static/` hoặc `null`; đây là URL ảnh, không phải upload file. `addresses` thay toàn bộ sổ địa chỉ (tối đa 20), server cấp `id` nếu chưa có; khi sửa giữ lại ID đã nhận. `addresses:[]` xóa toàn bộ. Tối đa một địa chỉ mặc định, ID không trùng. Điện thoại 9–15 chữ số, có thể bắt đầu `+`; trùng tài khoản khác trả 409. Không trả password_hash.

## Mã lỗi

| HTTP | Trường hợp |
|---|---|
| 401 | Thiếu/sai/hết hạn token |
| 403 | Tài khoản không phải CUSTOMER hoặc không ACTIVE |
| 404 | Món/quán/đơn/dòng giỏ không tồn tại hoặc không có quyền xem |
| 409 | Giỏ nhiều quán, món hết/quán đóng, giỏ rỗng, điện thoại trùng |
| 422 | Body/tọa độ/tùy chọn/voucher/trạng thái lọc không hợp lệ, ngoài bán kính |
| 501 | Cổng thanh toán/ví chưa tích hợp |
| 503 | AUTH_SECRET chưa cấu hình đúng |
