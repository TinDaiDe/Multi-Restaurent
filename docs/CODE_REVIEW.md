> Tài liệu nền của các đợt trước. Danh sách API/nút và thay đổi mới nhất ngày 25/11/2026 nằm trong [API_UI_ACTIONS.md](API_UI_ACTIONS.md) và [API_AUDIT_VI.md](API_AUDIT_VI.md); dùng hợp đồng hiện hành khi có khác biệt.

# Kết quả kiểm tra và triển khai backend

## Phạm vi hoàn thành

- **Đủ 48/48 API theo `Phân công CNPM.xlsx` (`Danh sách các API`):**
  - 16 endpoint Khách hàng (STT 1–16): 15 HTTP + WebSocket `/ws/orders/{order_id}/tracking`.
  - 5 endpoint Xác thực & Dùng chung (STT 17–21): `/api/v1/auth/register`, `login`, `logout`, `refresh` và `/api/v1/common/upload` (cùng route đọc tệp `GET /api/v1/common/uploads/{filename}`).
  - 11 endpoint Nhà hàng (STT 22–32): `/api/v1/merchant/...` kết nối PostgreSQL/PostGIS (`app/services/merchant.py`), phân quyền `RESTAURANT_MANAGER`, tự động hoàn ví khi từ chối đơn trả trước và phát sự kiện WebSocket `/ws/restaurant/orders` khi có đơn mới từ khách hàng.
  - 16 endpoint Tài xế & Admin (STT 33–48) + endpoint đọc ảnh bằng chứng giao hàng có xác thực.
- **Dữ liệu mẫu & Seeder (STT 21):** Bổ sung `migrations/008_seed_full_sample_data.sql` và `scripts/seed_full_data.py` (`--seed-full`) nạp đủ 10 Khách hàng, 3 Nhà hàng, 5 Tài xế và 50 Món ăn.
- **Giao diện tương tác 4 phân hệ (M1):** Bottom Navigation di động cho Khách hàng (`customer-layout.js`), Dashboard quán (`restaurant-portal.js`), ứng dụng Tài xế với GPS 10s / đếm ngược nhận cuốc 60s / cảnh báo khóa ví `< 100.000đ` (`driver-portal.js`) và Admin (`admin-portal.js`).
- **Kiểm thử E2E & Load Testing (STT 41, 42):** `tests/test_auth_and_merchant_api.py`, `tests/test_e2e_full_workflow.py` và `scripts/load_test.py` mô phỏng 500 kết nối WebSocket đồng thời & 500 HTTP requests.

## Những lỗi đã sửa

| Phát hiện | Xử lý |
|---|---|
| Router nhà hàng import `app.services.order_state_machine` không có trong ZIP | Thêm service tương thích để app và UI merchant demo khởi động được |
| Chưa có API khách hàng/tài xế/admin, dữ liệu frontend chủ yếu mô phỏng | Bổ sung route/service/schema/model cho các endpoint yêu cầu |
| Chưa kiểm tra tài khoản/vai trò/chủ sở hữu | HMAC bearer token có hạn, kiểm tra ACTIVE và role từ DB; chặn xem/sửa đơn của khách/tài xế khác |
| ORM coi các cột PostGIS GENERATED ALWAYS là cột ghi thông thường | Khai báo Computed, không INSERT giá trị vào cột geometry tự sinh |
| `datetime.utcnow()` không kèm timezone làm PostgreSQL có thể hiểu sai giờ | Dùng UTC có timezone cho default/onupdate ORM |
| Giá/topping có thể bị client sửa, thiếu ràng buộc giỏ | Tính lại giá từ DB, kiểm tra nhóm/tùy chọn, số lượng, tồn tại/khả dụng, chỉ một quán trong giỏ |
| Checkout có thể ghi một phần hoặc đặt trùng khi gửi đồng thời | Khóa user; Order/Item/Payment/Delivery/voucher/xóa giỏ trong một transaction |
| Nhận cuốc cần giới hạn thời gian và xử lý đua dữ liệu | Offer có expires_at 30 giây; PostGIS lọc khoảng cách; kiểm tra GPS, tiền COD, bận; khóa order/driver/delivery/wallet |
| Hoàn tất/hủy lặp có thể ghi tiền nhiều lần | Retry idempotent, unique posting theo ví/đơn/loại; trạng thái và sổ ví cập nhật cùng transaction |
| Chưa phân biệt COD cầm tiền mặt với thu nhập tài xế | Giữ chỗ nghĩa vụ COD khi nhận; khi giao ghi DELIVERY_EARNING và COD_DEDUCTION riêng, giải phóng tiền khóa |
| Hoàn tiền có thể tạo tiền khi COD chưa thu | Chỉ hoàn giao dịch PAID được đối soát, về ví CUSTOMER; COD chưa thu không được cộng tiền |
| Ảnh giao hàng có thể lộ qua thư mục public hoặc chấp nhận file giả | Kiểm tra định dạng/kích thước, re-encode, bỏ metadata; lưu private và tải qua endpoint có quyền |
| Phí mới có thể làm thay đổi đơn cũ | Cấu hình version hóa và snapshot hoa hồng/phí vào Order; giỏ/checkout dùng cùng pricing service |
| Chưa có audit can thiệp | Ghi trước/sau, actor, lý do cho thao tác admin và thay đổi trạng thái/tiền trọng yếu |
| `.env.example` lệch tên DB với Docker; README thiếu hướng dẫn | Đồng bộ cấu hình, hướng dẫn migration/token/demo/Postman |
| Migration in mật khẩu URL, tiếp tục khi lỗi và gợi ý SQLite không tương thích | Che mật khẩu, dừng/exit lỗi, chỉ hỗ trợ PostgreSQL/PostGIS, nâng cấp riêng --customer/--operations |

## Kiểm thử

**82 tests passed** trên PostgreSQL 17.11 + PostGIS 3.5.2, chạy SQL migrations thật trong schema riêng. Kiểm tra compile/import/OpenAPI và JSON Postman cũng hoàn tất.

Các nhóm chính:

- Hồi quy toàn bộ 39 ca khách hàng: danh mục, tùy chọn, giỏ, giá, checkout, voucher, hồ sơ, quyền sở hữu, REST/WS tracking.
- Driver: strict input, bật/tắt online, geometry PostGIS thực, GPS vào tracking khách, offer còn hạn/hết hạn/từ chối, ví thiếu COD/GPS cũ/ra khỏi bán kính, các bước giao hàng hợp lệ.
- Hoàn tất COD và trả trước, ảnh giả/ảnh thật và quyền đọc ảnh, chống bỏ qua bước/xác nhận thu COD, thu nhập và ví chính xác.
- Admin: vai trò, duyệt/khóa tài khoản, quán khóa bị ẩn khỏi catalog, can thiệp hủy, refund đúng một lần, gỡ tiền khóa COD, từ chối thanh toán sai lệch, audit/incidents/map/reports.
- Phí: ràng buộc dữ liệu, version cũ, giờ đêm/làm tròn km, thay đổi giá đơn mới và giữ snapshot đơn cũ.
- Migration chạy lại không mất dữ liệu/cấu hình.
- Gây lỗi ghi sổ/audit để xác nhận rollback cả tiền và trạng thái.
- Nhiều session PostgreSQL/thread thật: hai tài xế nhận cùng cuốc, hoàn tất lặp, hủy/hoàn tiền lặp, hủy đua với giao thành công. Mỗi trường hợp chỉ có một kết quả tiền hợp lệ.

Image Docker của dự án là PostgreSQL 15/PostGIS 3.3; chưa chạy riêng đúng image đó ở môi trường kiểm thử này. Các truy vấn/migration dùng tính năng có ở phiên bản đó.

## Lưu ý tích hợp & Môi trường kiểm thử

1. Khi chưa cấu hình `TEST_DATABASE_URL` (PostgreSQL + PostGIS), các bài kiểm thử tích hợp PostgreSQL thuần trong `tests/test_customer_api.py`, `tests/test_driver_admin_api.py`, `tests/test_operations_concurrency.py` và phần PostgreSQL của `tests/test_auth_and_merchant_api.py` sẽ được pytest đánh dấu `skipped`; các ca Unit, Contract 48 API, Seeder STT 21, E2E 4 tác nhân trên SQLite và Load Test 500 kết nối WebSocket vẫn chạy và kiểm chứng bình thường.
2. Cổng thanh toán bên thứ ba (`VNPAY`, `MOMO`) sử dụng `payment_token` xác nhận ở chế độ phát triển/sandbox; nếu không có `payment_token`, backend trả `501` để tránh ghi nhận thanh toán giả. Thanh toán ví `WALLET` khấu trừ trực tiếp số dư `wallets` trong cùng transaction.
3. Trong `Phân công CNPM.xlsx`, sheet `Danh sách các API` đạt 48/48 (100%); sheet `Multi-res` hoàn thành 47/49 hạng mục (còn lại STT 14 phân nhánh Git do workspace giải nén từ ZIP không có `.git` và STT 49 Slide/Video demo sản phẩm).
