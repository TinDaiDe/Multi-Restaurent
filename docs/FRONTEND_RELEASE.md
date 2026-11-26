# Frontend đã chỉnh theo yêu cầu

## Trang chủ khách hàng

- Desktop từ 960 px: chỉ vùng `foodResults` chứa thẻ món cuộn dọc. Ô tìm kiếm, danh mục, quán nổi bật và tiêu đề danh sách nằm ngoài vùng cuộn.
- Khung thông tin bên phải giữ nguyên vị trí/kích thước khi cuộn danh sách món. Nút thêm vào giỏ được giữ ở chân khung, có tổng tiền cập nhật theo số lượng và tùy chọn.
- Nút **Chi tiết nhà hàng** trong khung bên phải mở popup 7/3. Thông tin quán nằm trên thực đơn trong vùng trái cuộn; tùy biến món và nút thêm giỏ cố định bên phải. Chọn món cập nhật cả popup và món ở trang chủ.
- Điện thoại/tablet: bấm món để mở khung chi tiết từ dưới lên; có popup quán chuyển giữa thực đơn/chi tiết, nút đóng, phím Escape và giữ/khôi phục focus bàn phím.
- Ảnh do API trả về được hiển thị khi tải được. Nếu dữ liệu chưa có ảnh hoặc đường dẫn ảnh bị thiếu, dùng khung thay thế rõ ràng để tránh ảnh vỡ; không thay giá/món bằng dữ liệu mẫu.
- Sửa JOIN của API recommendations: mỗi món gắn đúng `menu_id`, không nhân bản theo số danh mục của quán. Bộ lọc danh mục trả đúng món.

## Những control được dọn

| Khu vực | Đã chỉnh |
|---|---|
| Điều hướng khách hàng | Gộp link trùng Khám phá/Thực đơn và Theo dõi/Lịch sử; giữ Khám phá, Đơn hàng, Giỏ và Hồ sơ |
| Menu nhà hàng/admin | Bỏ badge UC/FR, cụm chuyển nhanh phân hệ, nhãn RBAC/SLA kỹ thuật; làm rõ trang đang mở |
| Tài xế | Bỏ Đổi Actor; giữ Nhận cuốc, Đang giao, Thu nhập và công tắc sẵn sàng |
| Đăng nhập | Bỏ dropdown Preview URL và checkbox duy trì phiên không có handler; tài khoản mẫu nằm trong phần mở rộng |
| Giỏ hàng | Nút +/- có tên truy cập; tùy chọn radio không bắt buộc có mục Không thêm; thêm món hiển thị đúng tổng dự kiến |
| Lịch sử đơn | Đơn kết thúc không còn link theo dõi đang giao; giữ chi tiết/hóa đơn, đặt lại và đánh giá hợp lệ |
| Admin can thiệp đơn | Đơn đã hoàn tất/hủy/từ chối chỉ để tra cứu. Các trường tài xế/bán kính/thưởng chỉ hiện theo hành động được chọn |
| Tùy biến thực đơn | Thay ô JSON bằng form nhóm lựa chọn, tên lựa chọn, giá thêm và số lựa chọn tối thiểu/tối đa; dữ liệu vẫn gửi options_schema chuẩn qua API |
| Nhãn trạng thái | Hiển thị tiếng Việt thay cho mã trạng thái/vai trò; giá trị gửi API vẫn giữ enum gốc |

Các nút ghi dữ liệu giữ nguyên endpoint, ID thật và xử lý lỗi từ bản sửa API. Chưa bổ sung chat hoặc chuyển tiền ngân hàng thật.

## Tài nguyên và phát triển

- CSS Tailwind đã biên dịch và Leaflet đã được kèm trong `public/static`; chạy Python không cần Node hoặc tải Tailwind/Leaflet từ CDN.
- Dữ liệu tiles bản đồ, font web và ảnh từ URL bên ngoài vẫn cần kết nối tới nhà cung cấp tương ứng.
- Nếu sửa template/utility class và cần dựng lại tài nguyên: `npm install` rồi `npm run build`. Các file đã dựng sẵn nên thao tác này không bắt buộc để chạy ZIP.

## Kiểm chứng

`tests/browser_frontend_layout.py` kiểm scroll bằng vị trí khung trước/sau, không chỉ kiểm CSS:

- Desktop 1024×720, 1440×900 và 1920×1080: scroll chỉ thay đổi danh sách món, không đổi vị trí toolbar, khung chi tiết hoặc scroll cửa sổ.
- Điện thoại 390×844 và tablet 768×1024: mở/đóng khung chi tiết, popup quán và khôi phục focus; không tràn ngang.
- Các trang nhà hàng/admin/tài xế được mở ở chiều rộng điện thoại; kiểm không tràn ngang và không còn nút chuyển Actor.
- Form tùy chọn của quán tạo được nhóm size bắt buộc và lưu qua API.

Kết quả hiện hành được tóm tắt trong [TEST_RESULTS.md](TEST_RESULTS.md). Log và snapshot máy thử không được giữ trong mã nguồn. Ảnh chụp dùng để kiểm tra bố cục không được đóng gói vào mã nguồn.
