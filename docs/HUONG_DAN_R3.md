# Bản r3 — giao diện tài xế 3/7 và sửa chuyến mẫu thiếu phiên giao

Phiên bản: **2026.11.26-r3**. Dấu phiên bản hiện ở góc dưới mọi trang và cửa sổ chạy server.

## Nâng cấp database đang dùng

Dừng server cũ, giải nén vào thư mục mới. Giữ database, sao chép .env và ảnh cũ (Resource/uploads, Resource/delivery_proofs hoặc các đường dẫn đã cấu hình). Không cần nạp lại seed.

Từ thư mục chứa run_app.py, dùng Python trong môi trường của bạn:

```powershell
python -m pip install -r requirements.txt
python migrations/run_migration.py --audit
python run_app.py
```

Nếu chưa có môi trường:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe migrations/run_migration.py --audit
.\.venv\Scripts\python.exe run_app.py
```

--audit áp dụng 012, 013, **014**, có thể chạy lại. Database mới dùng --up. Không chạy --down hoặc nạp lại seed để sửa lỗi này. Khi mở http://127.0.0.1:8000, phải thấy Bản 2026.11.26-r3. Runner in đường dẫn Source để kiểm tra đúng thư mục. Có thể mở START_WINDOWS.cmd sau khi cài gói/cấu hình xong.

## Giao diện tài xế

- Desktop: 3 phần trái là lời mời còn hiệu lực, đếm ngược và Nhận/Từ chối. 7 phần phải có số km, cước, tiền cần thu ở khách, thu nhập, bản đồ, điểm lấy/giao và chi tiết món. Hai vùng cuộn riêng. Điện thoại/tablet xếp dọc, không tràn ngang.
- Chọn một thẻ chỉ xem trước; không gán tài xế. Chỉ Nhận cuốc mới thực sự nhận chuyến. Nhận, cập nhật bước và hoàn tất không tải lại trang/bản đồ. Hai URL Nhận cuốc/Đang giao dùng cùng giao diện, URL và điều hướng vẫn được cập nhật.
- Cước − hoa hồng + thưởng = thu nhập dự kiến theo snapshot của đơn. Đơn trả trước ghi Đã thanh toán — không thu thêm; không trình bày tiền thu COD 0 như một đơn có thu nhập 0.
- Khoảng cách lưu theo đơn/địa lý và tuyến OSRM là hai số có ý nghĩa khác nhau. Tuyến OSRM/thời gian có tính tham khảo, không tự đổi cước đã chốt. Map giữ zoom/tâm khi cập nhật GPS/trạng thái; chỉ căn lại khi đổi cuốc hoặc dùng nút bản đồ.
- Sau khi tới quán, nút Đã lấy món chỉ bật khi quán báo sẵn sàng. Đơn trả trước cần ảnh minh chứng, COD cần xác nhận thu đủ tiền. Hoàn tất xong về rảnh, có thông báo mã đơn đã giao; không tự nhận cuốc kế tiếp.

## Nguyên nhân đơn mẫu bị lỗi và cách sửa

Bộ seed cũ gắn tài xế demo vào cả ORD-2026-086 và ORD-2026-087. Đơn 087 không có bản ghi Delivery. API cũ chọn đơn đang mở dựa trên Order.driver_id, nên hoàn tất 086 xong nó chọn tiếp 087, dựng bước ASSIGNED giả và báo thiếu phiên khi cập nhật bước.

Bản r3 chỉ trả current trip khi đơn và phiên cùng tài xế, phiên còn hoạt động/chưa quyết toán, đơn chưa kết thúc. Phân công bất nhất khác xuất hiện trong driver.assignment_issues, không biến thành chuyến giả; tạm chặn nhận thêm để quản trị viên kiểm tra.

Migration 014 chỉ sửa đúng chữ ký đơn mẫu 087 bị thiếu phiên: bỏ liên kết tài xế sai, tạo phiên BROADCASTING chờ nhận thực sự, ghi audit. Không thay đổi thanh toán, tiền ví hoặc kết quả chuyến đã hoàn tất. Chuyến hợp lệ đang giao vẫn được giữ. Dữ liệu tạo mới từ r3 không tự gán các đơn mẫu đang mở cho tài xế.

Sau nâng cấp, nếu tài xế vẫn có chuyến hợp lệ, hoàn tất nó theo đúng bước; không xóa database. Đơn mẫu 087 chỉ có thể được nhận lại qua lời mời rồi Nhận cuốc, quán phải báo sẵn sàng trước khi lấy món.

## Tài khoản mẫu và đối chiếu đơn

Mật khẩu mặc định 12345678 nếu chưa đổi:

| Email | Vai trò / quán |
|---|---|
| driver@labep.vn | Tài xế demo |
| khachhang@labep.vn | Khách demo |
| partner@bepnha.vn | Bếp Nhà |
| partner2@greenbowl.vn | The Green Bowl (nếu đã nạp full seed) |
| partner3@bunbocoba.vn | Bún Bò Cô Ba (nếu đã nạp full seed) |

Lệnh chỉ đọc `python scripts/check_demo_accounts.py` đối chiếu tài khoản đang có và đơn gần nhất với quán/email chủ quán.

## Các sửa đổi trước vẫn được giữ

Khách bấm Chi tiết nhà hàng để mở popup 7/3 chứa thông tin quán, thực đơn và tùy chỉnh món. Khách/quán tìm địa chỉ, ghim bản đồ hoặc GPS; không nhập tọa độ số. Quán → Thực đơn → Thêm/Sửa món có Chọn ảnh từ thiết bị, preview và upload JPEG/PNG/WebP tối đa 5 MiB. JS/CSS có hash, HTML no-store.

Kiểm thử và giới hạn xem docs/TEST_RESULTS.md. Photon/OSRM trong browser test dùng HTTP fixture; tiles/ảnh ngoài bị chặn. Không xác nhận được chất lượng địa chỉ/tuyến trên mạng máy bạn. Định vị cần localhost hoặc HTTPS.
