**Bản hiện tại: 2026.11.26-r3** — Khởi động bằng `python run_app.py`; xem [hướng dẫn đúng phiên bản và tài khoản quán](docs/HUONG_DAN_R3.md).

# Multi-Restaurant — Frontend và API

FastAPI + Jinja2 + SQLAlchemy + PostgreSQL/PostGIS. Bản rà soát 26/11/2026 có **77 thao tác HTTP API, 4 WebSocket, 20 trang HTML và 23 bảng ứng dụng**.

- [Nút thao tác → API, dữ liệu và điều kiện](docs/API_UI_ACTIONS.md) — gồm cả nút cục bộ và 3 API chưa có nút riêng.
- [Danh sách route CSV](docs/API_ROUTES.csv) · [Bảng thao tác CSV](docs/API_UI_Coverage.csv) · [OpenAPI](docs/openapi.json).
- [Các sửa đổi theo nhóm A/B/C](docs/API_AUDIT_VI.md) · [Kiểm thử](docs/TEST_RESULTS.md) · [Đồng bộ báo cáo](docs/CHECKLIST_DONG_BO_BAO_CAO.md).
- [Bản đồ, chọn địa chỉ, tải ảnh và popup nhà hàng 7/3](docs/MAPS_AND_IMAGES.md) · [Bố cục frontend](docs/FRONTEND_RELEASE.md).

## Nâng cấp từ ZIP fixed trước (đã có migration 011)

Giữ `.env`, database và thư mục ảnh đã có; dùng mã nguồn mới. Cài dependency vào đúng môi trường Python:

```bash
pip install -r requirements.txt
python migrations/run_migration.py --audit
python migrations/run_migration.py --status
uvicorn mainsever:app --reload
```

`--audit` chạy migration **012_dispatch_generations.sql** và **013_maps_and_delivery_demo.sql**, có thể chạy lại, không nạp dữ liệu mẫu và không xóa dữ liệu. Migration thêm thế hệ điều phối/index ở 012; 013 chỉnh mặc định vùng giao và nâng một lần quán mẫu lên 15 km, giữ cấu hình quán đã tùy chỉnh; tổng số bảng vẫn là 23. Nếu database cũ chưa có 011, chạy `--customer` (khi thiếu 004), sau đó `--operations` để nâng cấp tới 013.

## Cài mới trên Windows / Python

Cần Python 3.10+ và PostgreSQL có PostGIS. `tzdata` đã nằm trong requirements để Windows đọc được `Asia/Ho_Chi_Minh`.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Điền chuỗi vừa tạo vào `AUTH_SECRET` và cấu hình `DATABASE_URL` của bạn trong `.env`. Có thể bật riêng database bằng `docker compose up -d postgres-gis`, sau đó:

```bash
python migrations/run_migration.py --up
# Tùy chọn, chỉ dành cho database demo:
python migrations/run_migration.py --seed-full
uvicorn mainsever:app --reload
```

Trang chủ: http://127.0.0.1:8000 — Swagger: http://127.0.0.1:8000/docs.

## Docker

Cấu hình `.env`, rồi chạy `docker compose up --build -d`. App tự đợi database và chạy migration tới 013. `AUTO_SEED=false` mặc định; dùng `true` cho database demo nếu cần dữ liệu đầy đủ. Các script migration có mã thoát khác 0 khi thất bại.

## Xác thực và thanh toán

- Đăng nhập bằng **email hoặc SĐT**. `username` trong body login là tên trường giao tiếp; tên hiển thị không còn được dùng làm định danh đăng nhập.
- Khách đăng ký được cấp token. Nhà hàng/tài xế chờ admin duyệt; phản hồi `approval_required=true` và token `null`. Sau duyệt phải đăng nhập để lấy token.
- Token theo Bearer cho HTTP; WebSocket nhận `{"token":"..."}` trong frame đầu. API kiểm tra vai trò và quyền sở hữu.
- COD và thanh toán ví nội bộ dùng số dư server. `WALLET` không cần và không tạo payment intent.
- `ENABLE_SANDBOX_WALLET=true` bật nạp/rút thử. `ENABLE_SANDBOX_PAYMENTS=true` bật biên nhận thử cho **VNPAY/MOMO**. Mặc định cả hai tắt; khi chưa bật trả 501. Đây không phải tích hợp chuyển tiền/cổng thanh toán thật.

## Tác vụ tự động

Chọn một cách chạy:

1. Trong app: đặt `ENABLE_BACKGROUND_MAINTENANCE=true`, `MAINTENANCE_INTERVAL_SECONDS=30` rồi khởi động lại. Docker đã truyền các biến này vào app.
2. Worker riêng: `python scripts/run_maintenance.py --interval 30`.
3. Chạy một lượt: `python scripts/run_maintenance.py --once`.

Worker hủy đơn còn `PENDING_CONFIRMATION` quá ngưỡng `RESTAURANT_ACCEPT_TIMEOUT_SEC` (mặc định 300 giây) và xóa payment intent hết hạn **chưa dùng**. Trạng thái được kiểm tra lại dưới khóa; không hủy đơn đã được quán nhận sau lượt quét ban đầu. Audit dùng `MAINTENANCE_ACTOR_ID` nếu cấu hình, nếu không chọn admin đang hoạt động đầu tiên; không có admin hợp lệ thì bỏ qua hủy đơn và ghi cảnh báo. Giữ nguyên biên nhận đã dùng để đối soát. PostgreSQL advisory lock ngăn nhiều worker cùng xử lý một chu kỳ.

## Phát triển frontend

CSS Tailwind và Leaflet được kèm sẵn; chạy Python không cần Node. Nếu sửa template/utility class: `npm ci` rồi `npm run build`. Desktop chỉ danh sách món cuộn; khung chi tiết cố định và có nút Chi tiết nhà hàng mở popup thực đơn 7/3. Điện thoại/tablet có chuyển giữa thực đơn và chi tiết món trong popup.

Các class controller nằm trong `public/static/js/`: `CustomerHome`, `CustomerPortal`, `DishPicker`, `MerchantPortal`, `DriverPortal`, `AdminPortal`, `ApiClient`, `FrontendUI` và `DishOptionsEditor`. Các modal nghiệp vụ được controller tạo và gọi API; 6 modal prototype không còn được include đã được bỏ.

## Kiểm thử

```bash
pip install pytest httpx playwright
# Chỉ trỏ vào database thử PostgreSQL/PostGIS; không dùng database thật.
# Windows PowerShell:
# $env:TEST_DATABASE_URL = 'postgresql+psycopg2://.../database_thu'
pytest -q
```

Không có `TEST_DATABASE_URL`, các test cần PostgreSQL sẽ skip; các test độc lập vẫn chạy. Fixture tự bật sandbox cho đúng ca test; không cần sửa mặc định production. Xem [TEST_RESULTS.md](docs/TEST_RESULTS.md) để chạy kiểm thử trình duyệt trên database demo cách ly.

Log máy thử, screenshot, dependency `node_modules`/`.venv`, dữ liệu database và `.env` thật không nằm trong gói mã nguồn. Lệnh `--down` là rollback xóa dữ liệu, không dùng để nâng cấp.
