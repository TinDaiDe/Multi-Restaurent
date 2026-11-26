> Tài liệu nền của các đợt trước. Danh sách API/nút và thay đổi mới nhất ngày 25/11/2026 nằm trong [API_UI_ACTIONS.md](API_UI_ACTIONS.md) và [API_AUDIT_VI.md](API_AUDIT_VI.md); dùng hợp đồng hiện hành khi có khác biệt.

# API tài xế và quản trị viên (33–48)

Bản này bổ sung đủ 16 API yêu cầu, cộng một endpoint đọc ảnh giao hàng có kiểm tra quyền. Tất cả thao tác đọc/ghi dùng chung PostgreSQL/PostGIS với API khách hàng, không dùng mảng dữ liệu mô phỏng.

## Nâng cấp và xác thực

Nếu đang chạy bản customer trước đó:

```bash
pip install -r requirements.txt
python migrations/run_migration.py --operations
uvicorn mainsever:app --reload
```

Nếu database mới, `--up` đã bao gồm migration 006. Nếu mới có 001–003, chạy `--customer` trước `--operations`. Migration 006 thêm các cột giao hàng, bảng lời mời, audit log, cấu hình phí và chỉ mục chống ghi sổ trùng; không đặt lại số dư hay đơn cũ.

Dùng cùng `AUTH_SECRET` đã cấu hình ở bản trước. Tất cả API tài xế cần user `DRIVER/ACTIVE`; tất cả API admin cần `ADMIN/ACTIVE`. Ví dụ cấp token cho tài khoản mẫu:

```bash
python scripts/issue_api_token.py 1  # ADMIN
python scripts/issue_api_token.py 3  # DRIVER
python scripts/issue_api_token.py 4  # CUSTOMER
```

Header: `Authorization: Bearer <token>`. Vai trò lấy từ database ở mỗi request; user không tự chọn vai trò trong body. Script cấp token chỉ chạy ở máy chủ/máy phát triển, không phải chức năng đăng nhập. Nhãn purpose cũ trong token được giữ để tương thích với bản customer; token vẫn bị kiểm tra quyền theo vai trò thực.

## Thử luồng giao hàng ngay

Bản r3 sửa dữ liệu mẫu: database tạo mới không tự gán đơn cho tài xế demo. Database cũ chạy `python migrations/run_migration.py --audit` để áp dụng 014: chỉ sửa đơn mẫu ORD-2026-087 bị gắn tài xế nhưng thiếu phiên, đưa về chờ điều phối; giữ các chuyến hợp lệ và thanh toán/số dư. Không cần tạo tài xế khác để né lỗi. Helper dưới đây vẫn dùng được khi muốn có bộ dữ liệu thử riêng:

```bash
python scripts/create_delivery_demo.py
```

Helper tạo tài xế mới với số dư mô phỏng 500.000đ (có giao dịch TOPUP), một đơn COD `READY_FOR_PICKUP`; tài xế ban đầu offline, lời mời bắt đầu sau khi bật online và gửi GPS; in `order_id`, `driver_token`, `admin_token`, `customer_token`, tọa độ. Không xóa giỏ hay sửa đơn/số dư hiện có. Đây là mô phỏng bước quán hoàn tất món để kiểm thử, không phải endpoint đặt hàng thật.

Dùng `--prepaid` để tạo dữ liệu mô phỏng đơn đã trả trước, sau đó thử upload ảnh. Cờ này chỉ tạo dữ liệu local; không gọi VNPay/MoMo.

Luồng thử:

1. Chạy helper, nhập token/order ID vào Swagger hoặc Postman, bật online rồi POST GPS. Chọn order_id trong offers nếu đang có nhiều cuốc demo chờ.
2. POST `/driver/orders/{order_id}/response` với `{"action":"ACCEPT"}` trong 30 giây.
3. PATCH `/step` lần lượt `ARRIVED_AT_STORE`, `PICKED_UP`.
4. POST `/complete` với `{"cod_collected":true}` cho COD; hoặc upload ảnh cho đơn trả trước.
5. GET `/driver/earnings`, GET tracking khách hàng, xem audit log và báo cáo admin.

Nếu đã hết đếm ngược, chạy helper mới để có cuốc mới. Lời mời cũ không được tự gia hạn. Trong luồng ứng dụng thông thường, tài xế gửi GPS định kỳ để phát hiện đơn mới đang chờ.

## 33 — PATCH `/api/v1/driver/status`

```json
{"is_online": true}
```

Chỉ nhận boolean thật, không nhận chuỗi `"true"`. Response `{driver,offers}`; `driver` chứa trạng thái trực tuyến/bận, vị trí và số dư ví. Offline ngừng nhận cuốc mới, vẫn giữ chuyến đang thực hiện. Bị admin khóa tài khoản thì mọi API tài xế trả 403.

## 34 — POST `/api/v1/driver/location`

```json
{"latitude": 10.778921, "longitude": 106.691405}
```

Kiểm tra vĩ độ -90..90, kinh độ -180..180, không nhận NaN/Infinity. PostgreSQL tự tính cột `drivers.geom` dạng POINT/SRID4326 từ tọa độ, cập nhật `last_active_at`. API khách hàng và WebSocket tracking đọc chính các cột này. Không cho tài xế sửa tọa độ người khác.

Sau cập nhật GPS hoặc trạng thái online, server tìm đơn chưa có tài xế trong các trạng thái `CONFIRMED/PREPARING/READY_FOR_PICKUP/WAITING_FOR_DRIVER`, quán đang hoạt động, pickup cách tài xế tối đa 7km theo PostGIS `ST_DistanceSphere`. Chỉ tài xế online, không có chuyến đang làm, GPS cập nhật trong 120 giây mới nhận lời mời. Mỗi tài xế tối đa 5 lời mời còn hạn, mỗi cặp đơn/tài xế được mời một lần.

Response `{driver,offers}`. Mỗi offer có `order_id`, `expires_at`, `seconds_remaining`, địa chỉ lấy/giao, phí giao, thu nhập ròng dự kiến và số tiền COD. Lời mời có hạn 30 giây tính theo đồng hồ server. Server kiểm tra lại thời hạn, GPS, bán kính, trạng thái ví/đơn lúc nhận.

Đây là cơ chế phát lời mời khi tài xế gửi status/GPS; chưa có worker điều phối nền hay push socket tới app tài xế. Không có lời mời cho đơn khách vừa đặt còn `PENDING_CONFIRMATION` cho đến khi module nhà hàng cập nhật trạng thái trong DB.

## 35 — POST `/api/v1/driver/orders/{order_id}/response`

```json
{"action": "ACCEPT"}
```

Hoặc `DECLINE`. Chỉ người được mời mới trả lời được. Không có offer trả 404; hết hạn/đã được xử lý hoặc điều kiện không còn hợp lệ trả 409. Từ chối không hủy đơn toàn sàn; các tài xế khác vẫn có thể được mời.

ACCEPT khóa đơn, tài xế, phiên giao hàng và ví theo thứ tự ổn định; hai tài xế không thể cùng nhận một đơn, một tài xế không thể nhận thêm chuyến khi đang bận. Các lời mời khác cho cùng đơn bị hủy. Retry ACCEPT của người đã nhận trả kết quả hiện tại với `idempotent=true`, không giữ tiền COD hai lần.

Với COD, giữ chỗ trong ví `max(0, tổng tiền khách phải trả − thu nhập ròng của tài xế)`. Số dư khả dụng phải đủ số này; tài khoản ví bị khóa điều phối không được nhận. Ví được giữ bằng `locked_balance`, chưa trừ tiền thật lúc nhận. Đơn trả trước không cần giữ COD. `min_required_balance` cũ không phải hạn mức cho quy trình này; điều kiện là đủ nghĩa vụ COD thực tế và không khóa điều phối.

Response `{action,trip,idempotent}` khi ACCEPT; `{action,order_id,idempotent}` khi DECLINE.

## 36 — GET `/api/v1/driver/orders/current`

Trả `{driver,trip,offers}`. `trip=null` khi không có chuyến; có chuyến thì `offers=[]`. API GET này chỉ đọc, không gia hạn hay tạo lời mời. Chỉ trả chuyến khi Order và Delivery cùng tài xế, đơn chưa kết thúc, Delivery còn hoạt động/chưa quyết toán. Dữ liệu gắn tài xế nhưng thiếu/sai phiên xuất hiện ở `driver.assignment_issues`, không bị giả thành một chuyến ASSIGNED. Hệ thống chặn nhận thêm khi tồn tại phân công cần kiểm tra.

Offer/trip bổ sung `platform_commission`, `driver_bonus`, `estimated_net_earning`, `delivery_distance_km`; offer có `payment_method/payment_status`. `cod_amount_due=0` ở đơn trả trước nghĩa là không thu thêm từ khách, không phải cước/thu nhập bằng 0. Thu nhập hiển thị theo snapshot đã chốt khi nhận cuốc. Bố cục hai trang nhận/đang giao thống nhất 3/7, chọn offer chỉ xem trước; nhận và hoàn tất dùng API hiện có, không tự nhận chuyến kế tiếp.

`trip` chứa điểm lấy (tên quán/địa chỉ/tọa độ/điện thoại), điểm giao (địa chỉ/tọa độ/tên/điện thoại khách), món, ghi chú, trạng thái thanh toán, `cod_amount_due`, phí giao, hoa hồng, thu nhập ròng và URL ảnh nếu có. Chỉ thấy chuyến của tài xế hiện tại. Đơn kết thúc không còn xuất hiện ở current; lịch sử giao thành công nằm trong earnings.

## 37 — PATCH `/api/v1/driver/orders/{order_id}/step`

```json
{"step": "ARRIVED_AT_STORE"}
```

Sau đó `{"step":"PICKED_UP"}`. Phải đúng tài xế được phân công. Không cho lấy hàng trước khi đến quán, không lấy khi quán chưa `READY_FOR_PICKUP/WAITING_FOR_DRIVER`, không đi lùi tiến trình.

ARRIVED được lưu ở `deliveries.arrived_at_store_at`, không đổi enum đơn cũ. PICKED_UP cập nhật thời điểm lấy hàng, trạng thái delivery và `orders.status=DELIVERING`, vì vậy khách nhìn thấy tiến trình mới. Chưa có kiểm tra geofence ở bước nhấn đến quán; GPS đầu vào là vị trí do thiết bị gửi.

`{"step":"DELIVERED","cod_collected":true}` gọi cùng nghiệp vụ hoàn tất/quyết toán như API 38, không đi vòng kiểm tra thu tiền. Với đơn trả trước cần ảnh, dùng API 38 multipart. Retry cùng bước trả `idempotent=true` khi phù hợp.

## 38 — POST `/api/v1/driver/orders/{order_id}/complete`

COD gửi JSON:

```json
{"cod_collected": true}
```

Hoặc gửi `multipart/form-data`:

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `cod_collected` | `true`/`false` | Xác nhận thu COD, bắt buộc true nếu đơn COD chưa thu |
| `proof` | file | Ảnh JPEG/PNG/WebP, tối đa 5 MiB và 20 megapixel |

Đơn trả trước bắt buộc upload ảnh và phải có bản ghi thanh toán PAID đủ tổng tiền. API không tự coi đơn chưa thanh toán là đã trả trước. COD bắt buộc xác nhận thu tiền; ảnh là tùy chọn. Phải đi qua PICKED_UP trước khi hoàn tất.

Ảnh được kiểm tra và mã hóa lại thành JPEG, bỏ metadata, lưu tên ngẫu nhiên ngoài thư mục public. URL đọc ảnh là endpoint bổ sung:

`GET /api/v1/orders/{order_id}/delivery-proof`

Chỉ khách chủ đơn, tài xế của chuyến hoặc admin ACTIVE được đọc. Không có token hoặc sai quyền không xem được file; header cache là private/no-store. `DELIVERY_PROOF_DIR` có thể đặt thư mục riêng; mặc định `Resource/delivery_proofs`, cần lưu bền vững khi triển khai. Bản ZIP không kèm ảnh người dùng/test.

Một transaction hoàn tất:

- Cập nhật `Order=COMPLETED`, `Delivery=DELIVERED`, các timestamp.
- Gỡ giữ chỗ COD.
- Cộng thu nhập ròng bằng giao dịch `DELIVERY_EARNING`.
- Nếu COD: trừ tổng tiền mặt đã thu bằng `COD_DEDUCTION`, đánh dấu giao dịch thanh toán và đơn PAID.
- Cộng doanh thu quán sau hoa hồng bằng `RESTAURANT_PAYOUT`.
- Cập nhật trạng thái bận, đồng bộ cột số dư tài xế cũ và ghi audit.

Ví dụ đơn 67.000đ, phí giao 15.000đ, hoa hồng giao 10%: tài xế được 13.500đ. Ví tăng 13.500đ thu nhập rồi giảm 67.000đ quyết toán COD, tài xế giữ 67.000đ tiền mặt. Tổng tài sản tăng đúng 13.500đ. Giữ chỗ khi nhận là 53.500đ. Không cộng thu nhập hai lần vào tiền mặt và ví.

Retry hoàn tất sau khi đã quyết toán trả `idempotent=true`; chỉ mục unique ngăn ghi lặp các giao dịch tiền cho cùng ví/đơn/loại. Lỗi ghi ví/audit rollback cả trạng thái và tiền. Đơn bị admin hủy không thể được tài xế hoàn tất tiếp.

Hoa hồng và doanh thu dùng tỷ lệ đã chụp trong Order. Voucher trong mô hình này do sàn chịu, không trừ doanh thu cơ sở của quán. Đây là sổ ví nội bộ; chưa có rút tiền/đối soát ngân hàng hay mô hình kế toán kép đầy đủ.

## 39 — GET `/api/v1/driver/earnings`

Query `from_date=YYYY-MM-DD`, `to_date`, `page`, `page_size` (1–100). Mặc định hôm nay tại `Asia/Ho_Chi_Minh`; chỉ gửi from_date thì xem ngày đó. Khoảng thời gian tối đa 367 ngày, bao gồm cả ngày cuối. Nên gửi đủ cặp ngày cho một khoảng tùy chọn.

Response gồm số chuyến đã giao, tổng phí giao, hoa hồng sàn từ phí giao, `net_earnings`, tiền COD đã thu, số dư/tiền khóa/khả dụng của ví, danh sách cuốc phân trang. Bộ lọc dùng `Delivery.delivered_at`. Các khoản chưa hoàn tất không được tính vào thu nhập.

## 40 — GET `/api/v1/admin/users`

Query: `role=customer|merchant|driver|admin`, `status=ACTIVE|PENDING_APPROVAL|SUSPENDED`, `q`, `page`, `page_size` (1–100). `merchant` ánh xạ `RESTAURANT_MANAGER`; cũng nhận tên enum đó. Tìm theo tên/email/điện thoại. Response `{items,page,page_size,total,total_pages}`, không trả password_hash.

## 41 — PATCH `/api/v1/admin/users/{user_id}/status`

```json
{"status": "ACTIVE", "reason": "Đã xác minh hồ sơ"}
```

Hoặc `SUSPENDED`, `PENDING_APPROVAL`. Lý do 3–255 ký tự. Duyệt tài xế/chủ quán cần có hồ sơ tương ứng, nếu thiếu trả 409. Khóa tài xế đặt offline và hủy các lời mời chờ; khóa chủ quán làm nhà hàng ngừng hoạt động và đóng nhận món. Khi mở khóa quán, `is_active=true`, còn `is_open` vẫn để chủ quán chủ động mở lại.

Endpoint không được thay đổi ADMIN hoặc tự khóa admin đang thao tác. Không tự hủy các đơn đang chạy khi khóa đối tác; admin dùng API 43 để quyết định từng đơn. Ghi audit trước/sau thay đổi.

## 42 — GET `/api/v1/admin/orders/incidents`

Query: `kind`, `delay_minutes` (mặc định 60), `unassigned_minutes` (mặc định 10), `page`, `page_size`.

| `kind` | Quy tắc |
|---|---|
| CANCELLED | Đơn CANCELLED hoặc REJECTED |
| UNASSIGNED | Đơn đã xác nhận/đang làm/sẵn sàng nhưng chưa có tài xế, thời điểm cập nhật quá ngưỡng |
| DELAYED | Đơn chưa kết thúc, tạo trước ngưỡng trễ |
| NO_DRIVER_ACCEPTED | Đơn chờ tài xế đã có offer nhưng không còn lời mời còn hạn/được nhận |

Bỏ kind để lấy hợp các nhóm. Mỗi dòng có mảng `reasons` vì có thể thuộc nhiều nhóm. Danh sách bao gồm dữ liệu lịch sử và phân trang; các ngưỡng là dấu hiệu vận hành theo quy tắc, chưa phải mô hình phát hiện bất thường bằng ML hay SLA tuyến đường.

## 43 — POST `/api/v1/admin/orders/{order_id}/cancel`

```json
{"reason": "Quán gặp sự cố, không thể hoàn tất đơn"}
```

Khóa đơn để không đua với tài xế hoàn tất. Chặn hủy đơn COMPLETED hoặc phiên đã quyết toán/giao thành công. Đơn đã hủy/từ chối trả idempotent, không hoàn lần hai.

Với giao dịch PAID, hoàn đúng số tiền đã thu vào ví CUSTOMER bằng giao dịch REFUND, cập nhật Payment/Order REFUNDED. Không gọi hoàn về VNPay/MoMo/ngân hàng; kênh hoàn của endpoint này là **ví nội bộ khách hàng**. Thanh toán không khớp tổng đơn trả 409 để đối soát, không tự tạo tiền. COD chưa thu không được cộng tiền vào ví khách; giao dịch đang UNPAID được đánh dấu FAILED khi hủy.

Gỡ giữ chỗ COD của tài xế, giải phóng trạng thái bận, đánh dấu delivery FAILED, hủy các offer và ghi lý do/audit trong cùng transaction. Response có `refund_amount`, `refund_destination`, `idempotent`.

## 44 — GET `/api/v1/admin/audit-logs`

Query `actor_id`, `action`, `entity_type`, `entity_id`, `page`, `page_size`. Mới nhất trước. Trả actor, hành động, đối tượng, dữ liệu trước/sau, lý do và timestamp. Không có API sửa/xóa audit log.

Các hành động chính: USER_STATUS_CHANGED, ADMIN_ORDER_CANCELLED, FEE_SETTINGS_CHANGED, DRIVER_STATUS_CHANGED, DRIVER_OFFER_ACCEPTED/DECLINED, DRIVER_STEP_CHANGED, DELIVERY_COMPLETED. Các cập nhật GPS thường xuyên không ghi từng điểm vào audit; vị trí mới nhất nằm trong Driver. Helper demo ghi DEMO_DELIVERY_CREATED.

## 45 — GET `/api/v1/admin/dispatch/map`

Trả `drivers` gồm tài xế online/ACTIVE, tọa độ đọc từ PostGIS, cờ GPS còn mới, trạng thái bận; `hotspots` là số đơn đang hoạt động/chưa có tài xế theo điểm lấy hàng của quán. Tài xế chưa có tọa độ có lat/lon null, GPS cũ có `gps_is_fresh=false`.

Drivers phân trang qua `page`, `page_size` (tối đa 500), có tổng số và total_pages để lấy hết. Hotspot tối đa 500, có cờ `hotspots_truncated`. Đây là dữ liệu cho bản đồ; chưa thay giao diện bản đồ HTML cũ. Hotspot là tổng hợp theo quán, không phải heatmap theo ô địa lý.

## 46 — GET `/api/v1/admin/reports/overview`

Query `from_date`, `to_date`; mặc định 30 ngày gần nhất, múi giờ Việt Nam, tối đa 367 ngày. Báo cáo theo nhóm đơn **được tạo trong khoảng ngày**, nhận trạng thái hiện tại của các đơn đó (`cohort=order_created_at`). Không phải báo cáo dòng tiền theo ngày trả tiền.

- GMV = tổng tiền món trước voucher của đơn COMPLETED.
- Transaction amount = tổng tiền khách trả, gồm phí ship và trừ voucher, của đơn COMPLETED.
- Phí sàn = hoa hồng quán + hoa hồng phí giao, theo tỷ lệ lưu trên từng đơn.
- `voucher_subsidy` và `net_fee_after_vouchers` tách chi phí voucher do sàn chịu.
- Tỷ lệ hoàn tất = completed_orders / total_orders, số 0..1; không có đơn trả 0.

## 47/48 — GET/PUT `/api/v1/admin/settings/fees`

GET trả cấu hình hiện tại cùng version. PUT gửi đủ các trường chỉnh sửa:

```json
{
  "version": 1,
  "base_fee": 15000,
  "base_distance_km": 2,
  "per_km_fee": 5000,
  "night_surcharge": 7000,
  "night_start_hour": 22,
  "night_end_hour": 6,
  "restaurant_commission_rate": 0.15,
  "driver_commission_rate": 0.10
}
```

Tỷ lệ là số 0..1 (0.15 = 15%). Phí không âm; khoảng cách cơ sở >0; giờ 0..23 và không trùng. Phụ phí đêm theo giờ Việt Nam, từ giờ bắt đầu (bao gồm) đến giờ kết thúc (không bao gồm), hỗ trợ qua nửa đêm.

Công thức phí = base_fee + ceil(max(0, distance_km − base_distance_km)) × per_km_fee + night_surcharge nếu giờ đêm. Thiếu tọa độ ở giỏ thì tạm tính phần cơ sở/phụ phí giờ hiện tại. Giá cuối cùng được tính lại tại lúc đặt; giờ giỏ và giờ đặt có thể khác nhau.

PUT khóa bản ghi và kiểm tra version. Version cũ trả 409, tải lại rồi sửa; thành công tăng version và ghi audit. Thay đổi áp dụng vào giỏ/báo giá và đơn mới, **không tính lại phí hay hoa hồng của đơn cũ**.

## Phần còn chưa nối giao diện

API tài xế/admin và API khách hàng dùng chung DB; nhận cuốc, GPS, trạng thái giao, hủy/hoàn ví và báo cáo đã liên thông. Các trang HTML/JS cũ vẫn là demo, chưa chuyển thành client của các API mới. Router merchant cũ vẫn dùng bộ nhớ; muốn khách đặt → quán nhận/làm → điều phối thật thì cần chuyển module merchant sang cùng DB. Helper local ở đầu tài liệu chỉ phục vụ thử luồng backend trong lúc phần merchant chưa chuyển.

Chưa có đăng nhập/đăng ký thật, worker điều phối nền, push socket tới tài xế, callback cổng thanh toán, rút/đối soát ngân hàng, hoặc Idempotency-Key trả lại response cũ của mọi endpoint. Các thao tác nhận/hoàn tất/hủy đã có kiểm tra idempotent và khóa DB theo nghiệp vụ.
