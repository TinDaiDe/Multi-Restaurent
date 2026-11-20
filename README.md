# Multi-Restaurant — API khách hàng, tài xế và quản trị viên

FastAPI + Jinja2 + SQLAlchemy, PostgreSQL/PostGIS. Cần Python 3.10+ và Docker Desktop.

## Chạy nhanh bằng Docker Full-Stack (khớp Mục 6.1.3)

```bash
docker compose up --build -d
```

App FastAPI tự động đợi `postgres-gis` healthy, chạy toàn bộ migration (`001`–`010` via `scripts/docker_entrypoint.py`) và phục vụ tại `http://127.0.0.1:8000` (Swagger: `http://127.0.0.1:8000/docs`). Đặt `AUTO_SEED=true` nếu muốn tự nạp bộ seed đầy đủ 50+ món khi khởi chạy.

## Chạy nhanh (Local Python + PostgreSQL Container)

1. Cài dependency:

   ```bash
   python -m venv .venv
   # Windows PowerShell
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Sao chép `.env.example` thành `.env`. Cấu hình database đã khớp với `docker-compose.yml` (`restaurent_db`). Tạo giá trị ngẫu nhiên riêng cho `AUTH_SECRET` (tối thiểu 32 ký tự):

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

3. Khởi động database:

   ```bash
   docker compose up -d
   ```

   Chờ database sẵn sàng. Nếu đây là database mới:

   ```bash
   python migrations/run_migration.py --up
   ```

   Nếu đã có database từ bản trước (001–003), chỉ nâng cấp, không nạp lại dữ liệu mẫu:

   ```bash
   python migrations/run_migration.py --customer
   python migrations/run_migration.py --operations
   ```

   Tùy chọn nạp dữ liệu mẫu cơ bản hoặc dữ liệu mẫu đầy đủ (STT 21: 10 Khách hàng, 3 Nhà hàng, 5 Tài xế, 50 Món ăn):

   ```bash
   python migrations/run_migration.py --seed       # Dữ liệu cơ bản + voucher demo
   python migrations/run_migration.py --seed-full  # Nạp đầy đủ 10 khách, 3 quán, 5 tài xế, 50 món
   python scripts/seed_full_data.py                # Hoặc chạy seeder trực tiếp và in thống kê
   ```

   Nếu đã dùng bản API khách hàng trước đó (đã có 004), chạy `python migrations/run_migration.py --operations` để nâng cấp 006 và 007.

4. Chạy app:

   ```bash
   uvicorn mainsever:app --reload
   ```

   Trang chủ: http://127.0.0.1:8000 — Swagger: http://127.0.0.1:8000/docs

5. Cấp token thử nghiệm ở terminal riêng, từ thư mục gốc:

   ```bash
   python scripts/issue_api_token.py 4  # Khách hàng
   python scripts/issue_api_token.py 3  # Tài xế
   python scripts/issue_api_token.py 1  # Admin
   ```

   Trong Swagger, bấm **Authorize** rồi nhập token. API danh mục khách hàng công khai; API còn lại kiểm tra token và vai trò tương ứng trong DB. Script cấp token chỉ dành cho máy chủ/người phát triển, không phải endpoint đăng nhập và không đưa `AUTH_SECRET` xuống trình duyệt.

## Tài liệu và request mẫu

- [Hướng dẫn API tài xế/admin 33–48](docs/DRIVER_ADMIN_API.md).
- [Postman tài xế/admin](docs/driver-admin-api.postman_collection.json).
- [Hướng dẫn 16 API khách hàng](docs/CUSTOMER_API.md): body, response, lỗi, tùy chọn món, tọa độ, WebSocket.
- [Kết quả kiểm tra code và giới hạn tích hợp](docs/CODE_REVIEW.md).
- [Postman Collection](docs/customer-api.postman_collection.json): import và điền biến `token`.
- `Routers/AuthAPI.py` & `app/schemas/auth.py`: 5 API Xác thực & Upload dùng chung (STT 17–21: `register`, `login` có khóa tạm sau `MAX_LOGIN_ATTEMPTS=5`, `logout`, `refresh`, `common/upload`) + phục vụ tệp upload.
- `Routers/WalletAPI.py`: Ví nội bộ (`GET /api/v1/wallet/me`, `POST /api/v1/wallet/topup`, `POST /api/v1/wallet/withdraw`) & cấp Sandbox Payment Token (`POST /api/v1/payments/sandbox/token`).
- `Routers/CustomerAPI.py`: 15 HTTP endpoints + WebSocket (`/ws/orders/{order_id}/tracking`) + đánh giá sau giao hàng (`POST /orders/{id}/review`, `GET /restaurants/{id}/reviews`) & `GET /vouchers`.
- `Routers/Restaurant.py`, `app/services/merchant.py`, `app/schemas/merchant.py`: 11 API Nhà hàng (STT 22–32) kết nối PostgreSQL/PostGIS + WebSocket `/ws/restaurant/orders` + tự phát điều phối tài xế khi xác nhận/sẵn sàng món.
- `Routers/DriverAPI.py`, `Routers/AdminAPI.py`: 16 API Tài xế & Admin (STT 33–48), cấu hình điều phối/GPS `GET /dispatch-config`, lộ trình `GET /orders/{id}/route-history`, WebSocket `/ws/driver/live` & `/ws/admin/dispatch-map`, quản lý Voucher (`/admin/vouchers`), tự hủy đơn chờ quá `300s` (`POST /admin/orders/auto-expire-pending`) và đọc ảnh giao hàng có quyền.
- `app/services/driver.py`, `admin.py`, `finance.py`, `fees.py`, `merchant.py`: điều phối, quyết toán, hoàn ví, can thiệp, biểu phí.
- `app/services/customer.py`: tính giá, voucher, tạo đơn (COD, WALLET, VNPAY/MOMO với `payment_token`), dữ liệu theo dõi.
- `app/schemas/customer.py`: kiểm tra dữ liệu đầu vào.
- `app/services/auth.py`: băm mật khẩu PBKDF2-HMAC-SHA256 / bcrypt seed, cấp và thu hồi bearer/refresh token (`revoked_tokens`).
- `app/model/customer.py`, `app/model/operations.py`, `migrations/004_customer_api.sql`, `migrations/007_auth_and_merchant_api.sql`, `migrations/008_seed_full_sample_data.sql`.
- `public/static/js/`: `customer-layout.js`, `customer-home.js`, `restaurant-portal.js`, `driver-portal.js`, `admin-portal.js` kết nối giao diện 4 phân hệ với REST/WebSocket API.
- `scripts/load_test.py`: Benchmark chịu tải 500 kết nối WebSocket đồng thời & 500 HTTP requests (`python scripts/load_test.py --ws 500 --http 500`).

Tất cả 48 API theo bảng phân công đã liên thông qua PostgreSQL/PostGIS dùng chung: đăng ký/đăng nhập, quản lý thực đơn quán, khách đặt đơn, quán nhận/nấu xong/từ chối hoàn ví, tài xế GPS/nhận cuốc/giao hàng, và admin giám sát/can thiệp/biểu phí/báo cáo.

Để thử luồng tài xế ngay sau khi seed, chạy:

```bash
python scripts/create_delivery_demo.py
```

Helper tạo tài xế mới và cuốc COD đã sẵn sàng, in token/ID để nhập Postman. Bật online, gửi GPS rồi nhận offer trong 30 giây. Không xóa giỏ hay sửa đơn đang có. Dùng `--prepaid` nếu muốn thử upload ảnh với dữ liệu mô phỏng đơn đã trả trước. Đọc hướng dẫn 33–48 để biết quy tắc tiền COD và demo.

## Kiểm thử

```bash
pip install -r requirements-dev.txt
```

Tạo một database PostgreSQL/PostGIS dành riêng cho kiểm thử, bật `CREATE EXTENSION IF NOT EXISTS postgis;` bằng tài khoản chủ database. Ví dụ Windows PowerShell:

```powershell
$env:TEST_DATABASE_URL="postgresql+psycopg2://dev_user:dev_password@localhost:5432/restaurent_test"
python -m pytest -q
```

Linux/macOS:

```bash
TEST_DATABASE_URL=postgresql+psycopg2://dev_user:dev_password@localhost:5432/restaurent_test python -m pytest -q
```

Test tạo schema ngẫu nhiên và xóa schema đó sau khi chạy; không xóa bảng trong `public`. Không có `TEST_DATABASE_URL` thì các test tích hợp được đánh dấu skip. PostgreSQL/PostGIS là bắt buộc; SQLite không hỗ trợ các kiểu dữ liệu của dự án.

## Lưu ảnh giao hàng

Ảnh upload lưu riêng tại `Resource/delivery_proofs` (hoặc biến `DELIVERY_PROOF_DIR`), được đọc qua endpoint có xác thực, không đặt trong public/static. Cần giữ thư mục này cùng DB khi triển khai/sao lưu. ZIP không kèm file ảnh upload hay token thật.

## Phân công ban đầu

- Thống kê số trang web.
- Vẽ ERD.
- Vẽ class diagram.
- Vẽ giao diện.
