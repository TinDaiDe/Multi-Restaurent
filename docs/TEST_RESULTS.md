# Kiểm thử — đợt rà soát API 26/11/2026

Môi trường: Python 3.12, PostgreSQL 17.12 + PostGIS 3.5, Chromium headless. Database thử được tạo riêng và hủy sau kiểm tra; không dùng database của người dùng.

## Bản 2026.11.26-r3 — tài xế

- 155 test API/giao dịch trên PostgreSQL/PostGIS thật, gồm sáu ca mới về seed rảnh, thiếu/sai phiên, migration không đổi tiền và chạy lại, không đụng phân công khác, đơn trả trước có thu nhập dương và quyết toán một lần.
- Tái tạo chính bộ seed cũ (086 có phiên, 087 thiếu phiên), chạy 014, hoàn tất 086, xác nhận tài xế rảnh; 087 chỉ đi tiếp sau thao tác nhận rõ ràng, hoàn tất ảnh trả trước thành công.
- `browser_driver_console.py`: 4 nhóm kiểm mới về 3/7, phân biệt tiền thu/thu nhập, giữ một bản đồ qua nhận→đến→lấy→ảnh/hoàn tất, cuốc mới chỉ preview đến khi bấm nhận, COD và mobile/tablet có cả chuyến đang hoạt động.
- Chạy cùng bốn bộ browser trước: tổng 31 nhóm thao tác, 20 trang; không lỗi JavaScript. API nghiệp vụ/database thật; Photon/OSRM dùng fixture, tiles/ảnh ngoài bị chặn.

## Bản 2026.11.26-r2 — kiểm từ ZIP giải nén

- Giải nén mã nguồn vào thư mục riêng rồi chạy lại 149 test và bốn script browser ở trên: 27 nhóm kiểm, 20 trang, không có lỗi JavaScript.
- Kiểm mỗi actor trả HTML no-store, nhãn phiên bản và header X-LaBep-Release; mọi JS/CSS dùng URL băm theo nội dung, trả must-revalidate.
- Đăng nhập thật ba chủ quán/khách bằng mật khẩu mẫu; đặt món của quán #2, kiểm chỉ chủ quán #2 xem thấy đơn. Bộ seed đầy đủ chỉ nạp trong schema thử và được rollback; không nạp lại database người dùng.
- Chẩn đoán check_demo_accounts.py chạy trên database thử: phân biệt email tồn tại/chưa có và liên kết đơn với quán/chủ quán, không đổi dữ liệu.
- Driver giữ nguyên đối tượng Leaflet, zoom và tâm qua GPS/cập nhật trạng thái; kiểm số GET current trong khoảng 12,5 giây khi WebSocket LIVE để phát hiện timer 5 giây chạy dư.

## API và giao dịch

- **155 passed**, không skip trong lần chạy đủ với PostgreSQL/PostGIS. Một cảnh báo deprecation của Starlette/httpx.
- Chạy với hai biến ENABLE_SANDBOX_WALLET và ENABLE_SANDBOX_PAYMENTS ở mức môi trường là **false**; fixture sandbox tự bật cho đúng test. Có ca riêng xác nhận 501 khi tắt.
- Bao phủ thêm: thưởng tài xế lớn hơn hoa hồng; báo cáo trừ thưởng; tám tổ hợp hoàn voucher (COD/WALLET × khách/admin/quán/hết hạn); hủy gọi lặp; rollback hủy khi audit thất bại; khách khác không hủy được; quán nhận và khách hủy đồng thời; trả token null cho đối tác chờ duyệt; gộp lockout email/SĐT.
- Có kiểm SQL ST_DWithin của eligible và ngân sách lời mời theo thế hệ. Kiểm cả tự quét kéo và phát đẩy sau khi ba lời mời cũ đã hết hạn và admin tạo đợt mới.
- Kiểm dọn intent chỉ xóa bản hết hạn chưa dùng; giữ biên nhận đã dùng. Worker nền được kiểm bật/tick/dừng; chu kỳ maintenance thực dùng database thử.
- Kiểm WS hủy: sự kiện khách/driver/bếp/admin và kết nối bếp WebSocket thật. Các ca cạnh tranh khóa DB dùng session/thread PostgreSQL thật.

## Trình duyệt

Bốn script chạy với API/database thật, không thay HTTP nghiệp vụ bằng mock:

1. `tests/browser_workflow.py`: **20 trang duy nhất, 11 nhóm thao tác**, 0 lỗi JavaScript. Toàn trình món → giỏ → báo giá → đặt → bếp nhận/ready → tài xế nhận/đến/lấy/giao COD → ví/thu nhập → hóa đơn. Kiểm thêm CRUD món, cấu hình quán/phí, quyền và ID can thiệp admin, phản hồi lỗi không báo thành công giả.
2. `tests/browser_frontend_layout.py`: **5 nhóm kiểm**, 0 lỗi JavaScript. Desktop 1024×720, 1440×900, 1920×1080: chỉ danh sách món cuộn, khung chi tiết/toolbar cố định. Điện thoại 390×844 và tablet 768×1024: bottom sheet, popup nhà hàng 7/3, đóng/focus; các phân hệ không tràn ngang. Kiểm form size/topping ghi qua API. DOM fixture nhân thẻ chỉ để tạo tràn vùng cuộn, không đổi API/dữ liệu thật.
3. `tests/browser_second_api_audit.py`: **6 nhóm kiểm mới**, 0 lỗi JavaScript. Hủy từ lịch sử và tracking; bếp bỏ đơn khỏi bảng sau cập nhật; thêm/sửa/xóa danh mục; lọc đơn gửi đúng query; báo cáo hiển thị thưởng; đăng ký đối tác không lưu token và chưa vào cổng tài xế.

4. `tests/browser_maps_and_uploads.py`: 5 nhóm kiểm thêm, 0 lỗi JavaScript. Tìm/chọn địa chỉ 10 km và đặt hàng, lưu địa chỉ từ ghim trên điện thoại, upload ảnh thật và thấy trên thực đơn, chủ quán chọn vị trí, driver giữ zoom/center qua polling/GPS, fullscreen, lỗi tuyến không vẽ đường giả và tải lại thành công. Không có ô tọa độ hiển thị trên các màn hình được kiểm.

Các test mới trong `test_maps_and_images.py` kiểm thêm giới hạn phạm vi/migration giữ lựa chọn quán và hợp đồng proxy. Photon/OSRM trong bài browser dùng HTTP fixture cục bộ để không phụ thuộc dịch vụ công cộng; không kiểm chất lượng dữ liệu tuyến/địa chỉ ngoài thực địa.

## Migration và mã nguồn

- Database mới chạy tới 013; chạy lại riêng `--audit` thành công. `--status` nhận đủ 23 bảng ứng dụng.
- Rollback được thử **chỉ trên database cách ly**, xóa đủ 23 bảng gồm payment_intents và giữ extension PostGIS.
- `node --check` cho 10 file JavaScript tự viết; `compileall` cho Python; `git diff --check`; `npm run build` đạt.
- Không đóng gói log/snapshot, ảnh chụp thử, dependency hay database vào source ZIP. Chỉ giữ test có thể chạy lại và tài liệu kết quả.

## Chạy lại

```bash
pip install -r requirements.txt
pip install pytest httpx playwright
# TEST_DATABASE_URL phải là database thử PostgreSQL/PostGIS.
pytest -q
```

Khi không cấu hình TEST_DATABASE_URL, test cần Postgres sẽ skip; đó không phải một lần kiểm chứng đầy đủ. Nếu chạy browser, khởi động app trên database demo cách ly, đặt BROWSER_BASE_URL và tùy chọn BROWSER_EXECUTABLE, rồi chạy bốn script theo thứ tự trên. Với script bản đồ, chạy provider fixture riêng và trỏ PHOTON_BASE_URL/OSRM_BASE_URL của server thử tới nó. Bật sandbox trên server browser nếu cần kiểm nạp/rút và biên nhận thử.

Ngoại lệ môi trường: các request tiles, ảnh, font ngoài hệ thống bị chặn ở bài browser để kiểm hành vi nội bộ; chưa kiểm chất lượng tuyến đường/nhà cung cấp bên ngoài. Không kiểm thanh toán ngân hàng/VNPAY/MOMO thật. Benchmark ASGI có sẵn trong dự án không chứng minh SLA triển khai thực tế hoặc hành vi nhiều app worker.
