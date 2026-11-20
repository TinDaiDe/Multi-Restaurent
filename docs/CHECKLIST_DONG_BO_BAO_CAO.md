# Checklist Đồng Bộ Code & Báo Cáo Đồ Án (Multi-Restaurant Food Delivery)

Tài liệu này tổng hợp toàn bộ điểm cần rà soát, chỉnh sửa trong file Word báo cáo (`CNPM_nhóm 2 multi restaurant.docx`) và 3 sơ đồ Activity Diagram (`01 / Luồng xử lý đơn hàng`, `5.2.1`, `5.2.2`) để đồng bộ 100% với mã nguồn thực tế trên nhánh `feat/full-api-integration`.

---

## 1. Trả Lời Nhanh Các Mục Nhóm Đang Phân Vân (Mục 4.5, 4.6 & Lỗi Soạn Thảo)

| Vị trí trong Word | Tình trạng hiện tại trong báo cáo | Quyết định & Việc cần sửa |
|---|---|---|
| **Mục 3.1** (Tiêu đề) | Ghi sai chính tả: `3.1 Các công cụ quãn lý dự án` | **Sửa thành:** `3.1 Các công cụ quản lý dự án`. |
| **Mục 4.5** (*Tham số cấu hình & Ngưỡng vận hành hệ thống*, trang 47–49) | Có cấu trúc rất tốt (3 bảng `4.5.1`, `4.5.2`, `4.5.3`) nhưng còn nhiều dấu ngoặc vuông `[...]` và vài giá trị lệch nhẹ với DB. | **GIỮ LẠI & LÀM SẠCH** (xóa hết dấu `[` `]`, đồng bộ giá trị theo bảng chi tiết ở Mục 2 dưới đây). Không nên xóa mục 4.5 vì đây là phần chứng minh hệ thống có ngưỡng kỹ thuật định lượng. |
| **Mục 4.6** (*MoSCoW & Ma trận truy vết RTM*, trang 49–51) | Bảng MoSCoW (24 Must Have / 3 Should Have `FR-03, FR-17, FR-28` / 1 Could Have `FR-12`) ổn; bảng RTM `US-01..US-15` còn placeholder `[TC-.. – Cập nhật sau Ch.7]`. | **GIỮ LẠI** toàn bộ MoSCoW và thay các ô `[TC-...]` bằng tên hàm/kịch bản kiểm thử thực tế ở Mục 5 bên dưới sau khi nhóm viết Chương 7. |
| **Chương 5 – Chương 8** (trang 51–53) | Mới có khung tiêu đề (và 3 dòng định hướng ở `6.1.1` Layered Architecture, `6.1.2` Hybrid SSR + RESTful API, `6.1.3` Docker Compose + FastAPI + PostgreSQL/PostGIS). | Bổ sung nội dung từ đặc tả kỹ thuật sẵn dùng ở **Mục 3** và **Mục 4** của tài liệu này. |

---

## 2. Bảng Đối Chiếu Sai Lệch Cần Chỉnh (Báo Cáo & Sơ Đồ vs Code Thực Tế)

### 2.1 Tham số Mục 4.5.1 – Spatial, GPS & Real-time
| Mã tham số | Báo cáo hiện ghi | Code & DB thực tế (`system_configs`) | Hành động đề xuất |
|---|---|---|---|
| `MAX_DISPATCH_RADIUS_KM` | `3.0 km` | `3.0 km` (`PRIMARY_DISPATCH_RADIUS_KM = 3.0`) | **Khớp 100%**, giữ nguyên. |
| `FALLBACK_DISPATCH_RADIUS_KM` | `[5.0] km` | `5.0 km` (`FALLBACK_DISPATCH_RADIUS_KM = 5.0`) | Bỏ dấu `[` `]`. |
| `DRIVER_OFFER_TIMEOUT_SEC` | `[30]s` | `30s` (`OFFER_SECONDS = 30`) | Bỏ dấu `[` `]` và **sửa biểu đồ 5.2.1** cho đồng nhất `30s`. |
| `MAX_DISPATCH_RETRY_COUNT` | `[3] lần` | `3 lần` (`MAX_DISPATCH_RETRY_COUNT = 3`) | Bỏ dấu `[` `]`. |
| `DRIVER_GPS_INTERVAL_SEC` | `[10]s` | `10s` (`GPS_INTERVAL_SECONDS = 10`) | Bỏ dấu `[` `]`. |
| `GEOFENCE_ARRIVAL_RADIUS_M` *(mới)* | Chưa liệt kê | `250 m` (`GEOFENCE_RADIUS_METERS = 250`) | Thêm vào bảng `4.5.1` (cảnh báo tài xế vào vùng lấy/giao). |
| `MAX_PLAUSIBLE_SPEED_KMH` *(mới)* | Chưa liệt kê | `150 km/h` (`MAX_PLAUSIBLE_SPEED_KMH = 150.0`) | Thêm vào bảng `4.5.1` (ngưỡng gắn cờ `is_anomaly` khi nhảy tọa độ). |
| `RESTAURANT_ACCEPT_TIMEOUT_SEC` | `[300]s` | Đã cài `300s` trong `system_configs` (`migrations/010_complete_features.sql`) + API `POST /api/v1/admin/orders/auto-expire-pending` (nút quét trên `/admin/orders-monitor`). | **Khớp code!** Bỏ dấu `[` `]` và ghi chú cơ chế Admin/cron quét hủy đơn quá `300s` + tự hoàn ví nếu đã trả trước. |

### 2.2 Tham số Mục 4.5.2 – Tài chính, Hoa hồng & Ví COD
| Mã tham số | Báo cáo hiện ghi | Code & DB thực tế (`fee_settings`, `wallets`, `deliveries`) | Hành động đề xuất |
|---|---|---|---|
| `PLATFORM_COMMISSION_RATE` | `[20]%` | Mặc định `0.1500` (**15%**) trong `FeeSettings.restaurant_commission_rate` | **Sửa thành `15%`** (có thể cấu hình động ở Admin Billing `/admin/billing-config` qua `PUT /api/v1/admin/settings/fees`). |
| `DRIVER_FEE_COMMISSION_RATE` | `[10]%` | Mặc định `0.1000` (**10%**) trong `FeeSettings.driver_commission_rate` | Bỏ dấu `[` `]`. |
| `PEAK_HOUR_MULTIPLIER` | `[1.2x]` (`[11:00–13:00]`, `[17:30–20:00]`) | `FeeSettings` hiện dùng `night_surcharge` + `night_start_hour`..`night_end_hour` (mặc định `22h–06h`), cùng `base_fee`, `base_distance_km`, `per_km_fee`. | Đổi tên/mô tả trong `4.5.2` theo cấu hình `fee_settings` thực tế (`base_fee`, `base_distance_km`, `per_km_fee`, `night_surcharge`) hoặc ghi rõ phụ phí giờ cao điểm là cấu hình tùy chỉnh mở rộng của `FeeSettings`. |
| `MIN_DRIVER_ESCROW_VND` | `[100.000]` | Tương ứng `wallets.min_required_balance` | Bỏ dấu `[` `]` và liên kết tên cột `min_required_balance`. |
| `MAX_DRIVER_COD_DEBT_VND` | `[500.000]` | Hệ thống giữ chỗ theo từng cuốc `R = max(0, total_amount - driver_net_earning)`, yêu cầu khả dụng `>= max(R, min_required_balance)` và có cờ khóa điều phối `is_locked_for_dispatch`. | Bỏ `[` `]`, giải thích rõ đây là ngưỡng nghiệp vụ khóa tài khoản đối soát; trên hệ thống kiểm soát trực tiếp qua `locked_balance` + `is_locked_for_dispatch`. |

### 2.3 Tham số Mục 4.5.3 – Bảo mật & Minh chứng
- Xóa toàn bộ dấu `[` `]` ở `ACCESS_TOKEN_EXPIRE_MIN = 60`, `REFRESH_TOKEN_EXPIRE_DAYS = 7`, `MAX_POD_IMAGE_SIZE_MB = 5`, `MAX_LOGIN_ATTEMPTS = 5` / khóa `15` phút; giữ nguyên `ALLOWED_POD_MIME_TYPES = JPG, PNG, WEBP`.
- **`MAX_LOGIN_ATTEMPTS = 5` & `LOGIN_LOCKOUT_MINUTES = 15` đã được cài thực tế** ở `POST /api/v1/auth/login` (`Routers/AuthAPI.py`) qua bảng `login_attempts` (trả `429` khi sai 5 lần liên tiếp, tự reset khi đăng nhập đúng).

### 2.4 Chỉnh sửa trên 3 Biểu Đồ Activity & Phạm Vi Bản Đồ / GPS
| Hạng mục | Điểm lệch hiện có | Việc cần sửa |
|---|---|---|
| **Biểu đồ `5.2.1`** (*Luồng xử lý đơn hàng liên phân hệ*) | Nhánh quyết định ghi `Nhận cuốc (60s)?` và nhãn `[Từ chối / Quá 60s]`. | **Sửa `60s` → `30s`** để khớp Mục `4.5.1` (`30s`) và `OFFER_SECONDS = 30`. Ghi chú thêm nhánh `Tìm tài xế (3.0 km)` có cơ chế mở rộng dự phòng **`5.0 km`** (`fallback`). |
| **Biểu đồ `5.2.1`** (Bước lấy món) | Nhánh `Đến quán: xác nhận đã đến` chạy song song trước khi lấy món. | Giữ đúng luồng; khi viết đặc tả mô tả rõ điều kiện backend: Tài xế chỉ bấm `PICKED_UP` khi đã qua bước `ARRIVED_AT_STORE` **và** quán đã báo `READY_FOR_PICKUP` / `WAITING_FOR_DRIVER`. |
| **Biểu đồ `01`** (*Luồng xử lý đơn hàng*) & **Mục `1.1.2`, `1.3`, `2.2.2`, `4.1.3`, `US-03`, `FR-10`** | Mục `1.1.2`/`1.3`/`4.1.3` loại trừ bản đồ/điều hướng hoặc nói chung chung, trong khi Biểu đồ `01` ghi *"Mở theo dõi vị trí giao hàng"* / *"theo dõi vị trí tài xế trên tuyến"* và `2.2.2` ghi *"Theo dõi trạng thái đơn & vị trí tài xế"*. | Viết rõ thống nhất toàn bài:<br>1. Hệ thống **CÓ** bản đồ trực quan OpenStreetMap + Leaflet (`driver/order-board`, `driver/delivery-active`, `tracking/{order_id}`, `admin/dispatch-monitor`), hiển thị marker, đường nối/tuyến OSRM, vệt `breadcrumbs`, vòng `3 km / 5 km`, ETA và cập nhật WebSocket `< 1s`.<br>2. Hệ thống **KHÔNG** làm dẫn đường turn-by-turn bằng giọng nói (Voice Turn-by-Turn Navigation) và **KHÔNG** làm Native Mobile App (chạy trên nền tảng Web Responsive). |
| **Biểu đồ `5.2.2`** (*Giữ chỗ ký quỹ và Quyết toán ví COD*) | Yêu cầu khi giải phóng `L = L - R_saved` phải **giữ nguyên `R_saved`** để đối soát lịch sử, không tính lại từ đầu. | **Đã khớp 100% với code!** (`deliveries.cod_reserved_amount` giữ nguyên giá trị `R_saved`; trạng thái đã giải phóng được đánh dấu qua cột mới `deliveries.cod_reserve_released_at` và kiểm tra bằng `has_unreleased_reserve()`). Không cần sửa biểu đồ `5.2.2`, chỉ cần mô tả thêm cột `cod_reserve_released_at` trong Chương 5/6. |

---

## 3. Đặc Tả Kỹ Thuật Bổ Sung Cho Chương 5 & Chương 6 (Copy-Paste Vào Word)

### 3.1 Thiết kế CSDL & PostGIS (`migrations/009_gps_tracking_and_dispatch_config.sql` & `010_complete_features.sql`)
1. **Cột `deliveries.cod_reserve_released_at TIMESTAMPTZ`:** lưu dấu thời điểm giải phóng ký quỹ COD thay vì ghi đè `cod_reserved_amount = 0`, bảo toàn giá trị `R_saved` phục vụ đối soát và đảm bảo tính bất biến (idempotency) khi hoàn tất/hủy đơn nhiều lần.
2. **Bảng `driver_location_logs`:** lưu lịch sử lộ trình (`breadcrumbs`) theo từng tài xế & đơn hàng (`id`, `driver_id`, `order_id`, `latitude`, `longitude`, `heading`, `speed_kmh`, `accuracy_m`, `is_anomaly`, `recorded_at`, cột sinh tự động `geom geometry(Point, 4326)`). Kèm 3 index: `(driver_id, recorded_at DESC)`, `(order_id, recorded_at ASC)`, và `GIST (geom)`.
3. **Bảng `system_configs`:** lưu 10 cặp `key/value` tham số vận hành khớp Mục `4.5.1` & `4.5.3` (`MAX_DISPATCH_RADIUS_KM`, `FALLBACK_DISPATCH_RADIUS_KM`, `DRIVER_OFFER_TIMEOUT_SEC`, `MAX_DISPATCH_RETRY_COUNT`, `DRIVER_GPS_INTERVAL_SEC`, `GEOFENCE_ARRIVAL_RADIUS_M`, `MAX_PLAUSIBLE_SPEED_KMH`, `RESTAURANT_ACCEPT_TIMEOUT_SEC`, `MAX_LOGIN_ATTEMPTS`, `LOGIN_LOCKOUT_MINUTES`).
4. **Bảng `order_reviews` & `login_attempts` (Migration `010`):** lưu đánh giá nhà hàng/tài xế sau hoàn tất đơn (cập nhật `rating_avg`/`rating_count`) và bộ đếm khóa tạm đăng nhập sai quá 5 lần trong 15 phút.
5. **PostGIS Geography GiST Index:**
   - `idx_restaurants_geog_gist ON restaurants USING GIST ((geom::geography))`
   - `idx_drivers_geog_gist ON drivers USING GIST ((geom::geography)) WHERE geom IS NOT NULL`
   - Truy vấn quét tài xế online có GPS còn hạn (`<= 120s`) thực hiện 2 tầng: ưu tiên `ST_DWithin(d.geom::geography, r.geom::geography, 3000.0)` (`3.0 km`), nếu chưa đủ điều phối mới mở rộng sang `5000.0 m` (`5.0 km`), sắp xếp theo `ST_Distance`.

### 3.2 Kiến Trúc Real-time, Ví & Docker Full-Stack (Chương 6)
- **Đóng gói Docker Full-Stack (`Dockerfile`, `docker-compose.yml`, `scripts/docker_entrypoint.py`):** chạy 2 container `postgres-gis` (`postgis/postgis:15-3.3` + healthcheck) và `app` (tự chờ DB, chạy migration `001`–`010`, khởi động `uvicorn`), khớp Mục `6.1.3`.
- **Pub/Sub trung tâm (`app/services/gps_hub.py`):** quản lý đồng bộ 3 nhóm kênh không khóa chặn (`order_waiters`, `driver_sockets`, `admin_sockets`), tự đánh thức luồng đẩy tracking đơn hàng ngay khi có sự kiện đổi trạng thái hoặc tọa độ tài xế mới.
- **Đăng nhập đồng bộ 4 cổng (`public/static/js/auth-portal.js`):** gắn JWT auth, đăng ký, đăng xuất và 4 nút đăng nhập nhanh tài khoản mẫu cho cả Customer, Restaurant, Driver, Admin; xử lý khóa tài khoản `429` khi vượt `MAX_LOGIN_ATTEMPTS = 5`.
- **Endpoints REST & WebSocket chính:**
  - `POST /api/v1/driver/location`: nhận `latitude`, `longitude`, optional `heading`, `speed_kmh`, `accuracy_m`; tính tốc độ suy diễn, gắn cờ `is_anomaly` nếu vượt `MAX_PLAUSIBLE_SPEED_KMH = 150 km/h` (nhưng vẫn HTTP `200` không làm sập phiên tài xế), tính khoảng cách geofence tới quán/khách (`250 m`), ETA và phát sóng cho Customer + Admin.
  - `GET /api/v1/driver/dispatch-config`: cung cấp bộ tham số từ `system_configs` cho giao diện Driver & Admin.
  - `GET /api/v1/orders/{order_id}/route-history`: trả lịch sử `breadcrumbs` có kiểm soát RBAC (`ADMIN`, `CUSTOMER` chủ đơn, `DRIVER` được gán) và tự động ẩn tọa độ realtime sau khi đơn đạt trạng thái kết thúc (`COMPLETED`, `CANCELLED`, `REJECTED`).
  - `GET /api/v1/wallet/me`, `POST /api/v1/wallet/topup`, `POST /api/v1/wallet/withdraw` & `POST /api/v1/payments/sandbox/token`: nạp/rút ví dùng chung, tôn trọng `locked_balance` (ký quỹ COD), và cấp Sandbox Payment Token cho đơn `WALLET`/`VNPAY`/`MOMO`.
  - `POST /api/v1/customer/orders/{order_id}/review`, `GET /api/v1/customer/restaurants/{restaurant_id}/reviews`, `GET /api/v1/customer/vouchers`, `GET/POST/PATCH /api/v1/admin/vouchers`, `POST /api/v1/admin/orders/auto-expire-pending`.
  - `GET /api/v1/admin/dispatch/map`: tổng hợp tài xế online, điểm nóng nhà hàng, danh sách 20 `recent_offers` gần nhất và cấu hình điều phối.
  - `WS /ws/driver/live`: xác thực frame đầu `{"token": "..."}` → đẩy snapshot `CONNECTED` & `NEW_OFFER`; hỗ trợ `PING`→`PONG` và frame `GPS_UPDATE`→`LOCATION_ACK`.
  - `WS /ws/orders/{order_id}/tracking`: xác thực frame đầu → nhận tín hiệu event-driven từ `gps_hub.subscribe_order` (thời gian chờ tối đa `0.9s`, đáp ứng `NFR-03 < 1s`), đẩy `TRACKING_UPDATED` kèm `pickup`, `dropoff`, `breadcrumbs`, `remaining_distance_km`, `eta_minutes`, thông tin tài xế; tự đóng mã `1000` khi `is_terminal = true`.
  - `WS /ws/admin/dispatch-map`: xác thực frame đầu `ADMIN` → đẩy `MAP_SNAPSHOT` và các sự kiện realtime (`DRIVER_LOCATION_UPDATED`, `DRIVER_STATUS_CHANGED`, `ORDER_UPDATED`, `ORDER_READY`, `OFFER_ACCEPTED`, `OFFER_DECLINED`, `TRIP_STEP_CHANGED`, `DELIVERY_COMPLETED`, `ADMIN_ORDER_CANCELLED`).
- **Frontend bản đồ (`public/static/js/gps-map-utils.js`):** Leaflet 1.9.4 + OpenStreetMap + OSRM route (tự fallback đường nội suy 20 điểm khi mất OSRM) + `createResilientSocket` với cơ chế **Exponential Backoff `1s → 15s`** và HTTP polling dự phòng mỗi `5s` (`NFR-11` / `E05`).

---

## 4. Kịch Bản Demo 3 Tab Khi Bảo Vệ Đồ Án

1. **Chuẩn bị 3 tab trình duyệt song song:**
   - **Tab 1 – Driver:** đăng nhập tài xế, mở `/driver/order-board` (thấy bản đồ Leaflet cùng vòng tròn `3 km` và `5 km`, bấm lên bản đồ để đặt tọa độ gần quán hoặc nhấn giữ online).
   - **Tab 2 – Customer:** đăng nhập khách, đặt món tại quán mẫu rồi mở `/tracking/{order_code}` (thấy marker Quán + Khách, timeline 5 bước).
   - **Tab 3 – Admin (tùy chọn thêm Tab 4 Merchant):** mở `/admin/dispatch-monitor` (thấy bản đồ đội xe, điểm nóng quán, bảng `DriverOffer` gần nhất).
2. **Trình diễn luồng realtime:**
   - Merchant bấm xác nhận / hoàn tất chế biến (`READY_FOR_PICKUP`) → ngay lập tức **Tab 1 Driver** nhận `NEW_OFFER` qua `WS /ws/driver/live` cùng đồng hồ đếm ngược `30s`.
   - Driver bấm **Chấp nhận** → **Tab 2 Customer** tự cập nhật bước 3 (hiển thị tên, biển số, SĐT, đánh giá và vị trí tài xế).
   - Driver sang `/driver/delivery-active`, bật **Mô phỏng GPS (OSRM Simulator)** → marker xe máy di chuyển mượt dọc tuyến phố trên **cả 3 tab** (Driver – Customer – Admin), vệt `breadcrumbs` xanh dương kéo dài dần, ETA & khoảng cách còn lại giảm theo thời gian thực (`< 1s`).
   - Driver bấm `Đã tới quán` → `Đã lấy hàng` → `Xác nhận giao & thu COD` (kèm chọn ảnh minh chứng nếu đơn trả trước) → Customer thấy đơn `COMPLETED`, tọa độ realtime được ẩn để bảo mật, ví COD của tài xế được giải phóng ký quỹ `locked_balance` trong khi DB vẫn lưu nguyên `cod_reserved_amount` (`R_saved`) và ghi nhận `cod_reserve_released_at`.

---

## 5. Ánh Xạ Test Case Cho Chương 7 & Bảng RTM (Mục 4.6)

| Hạng mục kiểm thử | File & Hàm Test trong repo | Điều kiện chạy |
|---|---|---|
| GPS Telemetry, `DriverLocationLog`, Anomaly Flag (`> 150 km/h` vẫn HTTP `200`) | `tests/test_gps_and_dispatch_upgrade.py::test_driver_location_logging_telemetry_and_anomaly_flag` | SQLite in-memory (chạy ngay không cần Postgres) |
| Điều phối `3.0 km` vs `5.0 km` fallback, ngoài `5.0 km` bị `409` khi accept, `/dispatch-config` | `tests/test_gps_and_dispatch_upgrade.py::test_spatial_dispatch_tiers_and_config` | SQLite in-memory |
| `GET /api/v1/orders/{id}/route-history`, RBAC & ẩn GPS khi đơn kết thúc | `tests/test_gps_and_dispatch_upgrade.py::test_route_history_rbac_and_terminal_privacy` | SQLite in-memory |
| Realtime WebSocket (`NEW_OFFER`, `GPS_UPDATE`, Customer `< 1s`, Admin map stream) | `tests/test_gps_and_dispatch_upgrade.py::test_realtime_websockets_driver_customer_admin` | SQLite in-memory |
| Bảo toàn `R_saved` & idempotency khi hoàn tất COD và Admin hủy đơn | `tests/test_gps_and_dispatch_upgrade.py::test_cod_r_saved_preserved_on_complete_and_admin_cancel` | SQLite in-memory |
| Kiểm tra UI Leaflet 4 màn hình bản đồ | `tests/test_gps_and_dispatch_upgrade.py::test_map_ui_templates_contain_leaflet_markers` | FastAPI `TestClient` |
| Khóa đăng nhập sai 5 lần (`429`), Ví nạp/rút, Sandbox Checkout, Đánh giá sao, Voucher CRUD & Auto-expire `300s` | `tests/test_complete_platform_features.py` (7 ca kiểm thử) | SQLite in-memory + FastAPI `TestClient` |
| Toàn trình E2E 4 tác nhân + 500 WebSockets benchmark | `tests/test_e2e_full_workflow.py` | SQLite in-memory |
| Tranh chấp đa luồng (`SELECT ... FOR UPDATE`), PostGIS thực, rollback giao dịch | `tests/test_customer_api.py`, `tests/test_driver_admin_api.py`, `tests/test_operations_concurrency.py` | PostgreSQL/PostGIS (`TEST_DATABASE_URL`) |
