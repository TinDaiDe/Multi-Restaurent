# Bản sửa giao diện 2026.11.26-r2

Bản này có nhãn **Bản 2026.11.26-r2** ở góc dưới. File JS/CSS có mã theo nội dung, HTML không lưu cache. Nếu không thấy nhãn, trang đang được phục vụ từ bản khác; hãy kiểm tra đường dẫn Source ở cửa sổ chạy server. Việc gọi API lấy trạng thái không đồng nghĩa bản đồ bị tạo lại.

## Chạy đúng bản mới trên Windows

1. Dừng server cũ bằng Ctrl+C tại cửa sổ CMD đang chạy nó.
2. Giải nén ZIP vào thư mục mới; không chép đè lẫn file frontend cũ. Giữ database đang dùng. Sao chép .env, các tệp ảnh trong Resource/uploads và Resource/delivery_proofs (hoặc thư mục UPLOAD_DIR/DELIVERY_PROOF_DIR đã cấu hình) từ bản cũ nếu cần. Không cần sao chép .venv.
3. Mở terminal trong thư mục có run_app.py, tạo môi trường/cài gói:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe migrations/run_migration.py --audit
.\.venv\Scripts\python.exe run_app.py
```

Database mới chưa có bảng dùng --up thay --audit. Với database đang dùng, --audit chỉ áp dụng các migration sửa; không nạp lại dữ liệu mẫu. Sau khi đã cài gói, lần sau có thể mở START_WINDOWS.cmd. Runner in phiên bản và đường dẫn nguồn đang chạy; không tự bật reload. Nếu cổng 8000 bận, dừng tiến trình server cũ trước.

4. Mở http://127.0.0.1:8000 và kiểm nhãn Bản 2026.11.26-r2; dùng Ctrl+F5 một lần nếu tab đang mở từ bản cũ.

## Tài khoản và quán nhận đơn

Mật khẩu mặc định **12345678**, chỉ còn đúng nếu chưa đổi mật khẩu.

| Email | Vai trò / Quán | Dữ liệu mẫu |
|---|---|---|
| partner@bepnha.vn | Bếp Nhà — Cơm Ngon Mỗi Ngày | Cơ bản |
| partner2@greenbowl.vn | The Green Bowl — Salad & Healthy Food | Đầy đủ |
| partner3@bunbocoba.vn | Bún Bò Cô Ba — Hương Vị Miền Trung | Đầy đủ |
| khachhang@labep.vn | Khách hàng | Cơ bản |
| customer2@labep.vn … customer10@labep.vn | Khách hàng bổ sung | Đầy đủ |

Hai quán sau và khách bổ sung chỉ tồn tại khi database đã nạp dữ liệu mẫu đầy đủ. Không tự nạp lại seed vào database đang có dữ liệu để khắc phục đăng nhập. Tài khoản tự đăng ký dùng mật khẩu đã đăng ký; hệ thống không đọc lại mật khẩu đó.

Chẩn đoán database của bạn, **chỉ đọc**:

```powershell
.\.venv\Scripts\python.exe scripts/check_demo_accounts.py
```

Lệnh in tài khoản nào thực sự tồn tại, quán gắn với chủ quán, mật khẩu mẫu còn dùng được hay đã đổi, và 10 đơn mới nhất kèm email chủ quán nhận đơn. Bảng đơn của quán chỉ hiển thị đơn thuộc quán đó; không mở quyền xem đơn quán khác. Bản r2 hiện tên/mã/địa chỉ quán ngay trên bảng đơn. Khi đối chiếu đơn cũ, chọn trạng thái Tất cả rồi bỏ lọc ngày nếu có.

## Thay đổi giao diện

- Chi tiết món trang chủ có dòng **Chi tiết nhà hàng**. Bấm mở popup: 7 phần trái hiển thị thông tin quán phía trên và thực đơn khi cuộn xuống; 3 phần phải hiển thị món đang chọn. Chọn món thay chi tiết bên phải và món ở trang chủ. Không còn tab Thực đơn quán trong khung chi tiết món.
- Thanh toán, hồ sơ khách, thông tin quán và các trang vai trò không có ô số kinh/vĩ độ hiển thị. Tọa độ vẫn là dữ liệu nội bộ để xử lý giao hàng. Dùng Tìm địa chỉ / Chọn trên bản đồ / GPS.
- Bản đồ tài xế tạo một lần, giữ zoom/tâm khi nhận GPS và trạng thái. WebSocket là nguồn cập nhật chính; đồng bộ an toàn mỗi 30 giây khi đã kết nối, dự phòng 5 giây khi mất kết nối. Không còn timer HTTP 5 giây luôn chạy song song với WebSocket. Nút thao tác vẫn cập nhật tức thời.
- Bản đồ được sửa thanh công cụ, nút zoom, biểu tượng SVG phân biệt tài xế/quán/khách, tuyến có viền sáng; hỗ trợ phóng to toàn màn hình. Leaflet hiển thị bản đồ OSM; OSRM chọn đường ngắn nhất trong các phương án trả về, không bảo đảm ngắn nhất tuyệt đối.
- Quán → Thực đơn → Thêm/Sửa món → Chọn ảnh từ thiết bị → đợi tải xong → Lưu. Có xem trước. Tệp JPEG/PNG/WebP tối đa 5 MiB.

Định vị cần localhost hoặc HTTPS. Tiles, tìm địa chỉ và tuyến cần Internet. Chi tiết kiểm thử trong docs/TEST_RESULTS.md. Test trình duyệt dùng fixture Photon/OSRM và chặn nội dung ngoài; không xác nhận được chất lượng tiles/địa chỉ/tuyến ở mạng máy bạn.
