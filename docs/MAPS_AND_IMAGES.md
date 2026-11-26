# Bản đồ, địa chỉ, ảnh món và popup nhà hàng — 26/11/2026

## Những gì đã sửa

| Vấn đề đã gặp | Hành vi mới |
|---|---|
| Cách quán mẫu khoảng 10 km bị chặn | Quán mẫu Bếp Nhà được nâng từ 7 lên 15 km trong migration 013. Chủ quán vẫn đặt phạm vi giao riêng tại Thông tin quán. Khách thấy giới hạn và thông báo khoảng cách rõ ràng trước khi chốt đơn. |
| Người dùng phải nhập kinh/vĩ độ | Các ô số đã được bỏ khỏi giao diện mọi vai trò. Khách và chủ quán tìm địa chỉ, chọn kết quả, bấm bản đồ/kéo ghim hoặc dùng GPS; ứng dụng tự giữ tọa độ trong dữ liệu nội bộ. Tài xế dùng định vị thiết bị. |
| Bản đồ cứ tự kéo về mức zoom cũ | Tạo bản đồ một lần, cập nhật marker đang có. Không gọi fitBounds sau mỗi polling/GPS. Chỉ tự căn khung ở đầu cuốc hoặc khi người dùng bấm nút xem toàn tuyến/về vị trí. |
| Bản đồ nhỏ, khó thao tác | Leaflet có cuộn chuột, pinch zoom, nút phóng to thành vùng toàn màn hình, biểu tượng quán/khách/tài xế và nút xem từng điểm. |
| Chưa có đường đi thực | OSRM trả tuyến đường bộ; vẽ polyline trên Leaflet, kèm khoảng cách và thời gian tham khảo. Chọn tuyến có khoảng cách ngắn nhất trong các phương án OSRM trả về. Khi dịch vụ lỗi, giữ bản đồ và báo chưa có tuyến; không giả đường đi bằng đoạn thẳng. Có nút Tải lại tuyến. |
| Chi tiết quán và thực đơn chưa đúng bố cục | Nút Chi tiết nhà hàng trong khung món mở popup 7/3: bên trái có thông tin quán ở trên và thực đơn phía dưới, cùng vùng cuộn; bên phải giữ chi tiết/tùy biến món và nút thêm giỏ cố định. Chọn món cập nhật cả khung popup và món đang xem trên trang chủ. |
| Chưa có nút tải ảnh món | Có file picker, trạng thái tải và xem trước trong Thêm/Sửa món. Ảnh ghi qua API upload, URL lưu vào món, hiển thị trên trang chủ/thực đơn. Hồ sơ khách và thông tin quán cũng có chọn ảnh. |

Không có thành phần Google Maps hoặc yêu cầu Google API key. Bản đồ dùng Leaflet + OpenStreetMap; tìm địa chỉ dùng Photon; tuyến đường dùng OSRM.

## Cách tải ảnh món

1. Đăng nhập tài khoản nhà hàng, mở **Thực đơn**.
2. Bấm **Thêm món** hoặc **Sửa** món cần cập nhật.
3. Trong phần ảnh, bấm **Chọn ảnh từ thiết bị**. Chấp nhận JPEG, PNG hoặc WebP, tối đa 5 MiB và 20 megapixel.
4. Đợi hiện **Ảnh đã tải lên**, kiểm tra ảnh xem trước rồi bấm **Lưu món**.

Nếu tải chưa xong, thao tác Lưu chờ hoàn tất; nếu tải lỗi, form không ghi ảnh giả thành công. Server kiểm tra nội dung, mã hóa lại JPEG, bỏ metadata và sinh tên tệp ngẫu nhiên. File nằm trong UPLOAD_DIR hoặc Resource/uploads mặc định, Docker dùng volume app_uploads. Giữ thư mục này khi thay mã nguồn; ZIP không chứa ảnh riêng đã tải trong quá trình dùng app.

## Chọn địa chỉ

- **Khách / thanh toán:** nhập địa chỉ rồi Tìm địa chỉ → chọn kết quả → Dùng địa điểm này; hoặc Chọn trên bản đồ/GPS. Ghi số nhà, tầng/phòng chi tiết vào ghi chú khi cần.
- **Khách / sổ địa chỉ:** mỗi địa chỉ có bộ chọn bản đồ; Lưu hồ sơ để ghi lại.
- **Nhà hàng / Thông tin quán:** chọn vị trí quán trên bản đồ hoặc GPS và Lưu thông tin quán; không nhập số tọa độ.
- **Tài xế:** cho phép trình duyệt dùng vị trí. Có Lấy lại GPS; định vị trình duyệt cần localhost hoặc HTTPS. Hệ thống không giả vị trí tài xế bằng nơi gõ trong ô tìm địa chỉ.

Thay tên địa chỉ trong form sẽ bỏ vị trí đã chọn để tránh gửi tên một nơi kèm điểm của nơi khác. Chọn lại địa điểm sau khi sửa địa chỉ. Nếu tìm kiếm chưa có số nhà, ghim trực tiếp tại điểm nhận; dịch vụ tìm tên tạm bận vẫn giữ được điểm ghim/GPS.

## Phạm vi giao và khoảng cách

Migration 013 nâng **một lần** phạm vi 7 km chưa chỉnh của quán mẫu có slug bep-nha-com-ngon-moi-ngay và chủ partner@bepnha.vn lên 15 km. Các phạm vi tùy chỉnh khác được giữ nguyên. Có dấu migration trong system_configs để lần chạy lại không ghi đè lựa chọn của chủ quán. Nhà hàng tạo mới mặc định 15 km; form cho phép chủ quán chỉnh tới 50 km.

Khoảng cách khách–quán để ước tính phí vẫn là khoảng cách địa lý; tuyến đường OSRM của tài xế là đường bộ riêng, không đổi tổng tiền đã chốt. Khoảng cách tài xế–quán để phát lời mời là quy tắc điều phối 3/5 km, khác với vùng quán nhận giao cho khách. Khi demo xa quán mẫu, chủ quán có thể chọn lại vị trí quán đúng trên bản đồ hoặc admin dùng phạm vi điều phối phù hợp.

OSRM public driving profile không bảo đảm nghiệm tối ưu khoảng cách trên mọi con đường hoặc luật riêng xe máy. App chọn phương án ngắn nhất trong tập tuyến nhà cung cấp trả về, không gọi đó là ngắn nhất tuyệt đối. Hình vẽ đi theo đường bộ thật do OSRM trả, không tự nối đường thẳng khi thiếu dữ liệu.

## Nâng cấp

Giữ .env, database và ảnh đã có. Từ thư mục gốc:

```bash
pip install -r requirements.txt
python migrations/run_migration.py --audit
python migrations/run_migration.py --status
python run_app.py
```

--audit chạy migration 012 và 013, có thể chạy lại, không seed lại/xóa dữ liệu. Tổng số bảng vẫn là 23. Database mới dùng --up. Node không bắt buộc để chạy: CSS/Leaflet đã được kèm; sửa frontend rồi cần dựng lại thì npm ci và npm run build.

Cấu hình nhà cung cấp nếu cần:

```dotenv
PHOTON_BASE_URL=https://photon.komoot.io
OSRM_BASE_URL=https://router.project-osrm.org
```

Các dịch vụ công cộng phục vụ demo, có thể thiếu địa chỉ hoặc giới hạn lưu lượng. Proxy giới hạn 1 yêu cầu/giây theo nhóm dịch vụ trong mỗi tiến trình, cache ngắn hạn và không gọi tìm kiếm theo từng phím gõ. Với lượng dùng lớn, trỏ tới dịch vụ riêng. Tải bản đồ/địa chỉ/tuyến cần kết nối Internet; bộ chọn ghim/GPS vẫn hỗ trợ chọn điểm khi tìm kiếm lỗi.

## Kiểm thử

- 149 test API/giao dịch đạt trên PostgreSQL/PostGIS thật; gồm địa chỉ khoảng 10 km, phạm vi tùy chỉnh 7 km, migration giữ cấu hình quán, proxy địa chỉ/tuyến và ảnh upload → lưu món → phục vụ tệp.
- Trình duyệt thật kiểm popup 7/3 ở ba cỡ desktop và chuyển menu/chi tiết trên điện thoại/tablet, giữ khung phải khi cuộn trái, cập nhật món gốc sau khi chọn.
- Kiểm bản đồ không đổi zoom/center qua nhiều lần cập nhật, phóng to/thu nhỏ, tuyến OSRM, lỗi nhà cung cấp không tạo đường giả và tải lại tuyến.
- Kiểm ảnh từ PNG thật qua upload, xem trước, lưu vào món và ảnh hiển thị trên thực đơn khách.

Test browser dùng API/database thật; Photon/OSRM được thay bằng HTTP fixture cục bộ để kiểm hành vi ổn định, còn tiles/ảnh ngoài hệ thống bị chặn. Không khẳng định đã kiểm chất lượng địa chỉ/tuyến tại nhà người dùng. Xem docs/TEST_RESULTS.md và các script tests/browser_*.py.
