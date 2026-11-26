# Đồng bộ báo cáo với bản mã nguồn 26/11/2026

## Các số liệu cấu trúc

- 77 thao tác HTTP API (đếm theo cặp method + path), 4 WebSocket, 20 trang HTML.
- 23 bảng ứng dụng; `spatial_ref_sys` của PostGIS không tính vào số này.
- Migration mới nhất: **014**. Có thể nâng cấp database đã có 011 bằng `python migrations/run_migration.py --audit` (chạy 012, 013 và 014).
- Bảng chi tiết các migration cuối (`012`–`014`):
  - `012_dispatch_generations.sql`: bổ sung `dispatch_generation` trên `orders` và `driver_offers`, cùng index `idx_driver_offers_order_generation` và `idx_payment_intents_unused_expiry` để tách ngân sách lời mời giữa các đợt điều phối lại và tối ưu dọn `payment_intents` hết hạn.
  - `013_maps_and_delivery_demo.sql`: nâng một lần phạm vi giao mặc định quán mẫu Bếp Nhà (`bep-nha-com-ngon-moi-ngay`) từ 7 km lên 15 km có cờ `DEMO_DELIVERY_RADIUS_V13_MIGRATED` để không ghi đè lựa chọn tùy chỉnh.
  - `014_driver_demo_orphan.sql`: sửa một lần đơn demo mồ côi `ORD-2026-087` (gỡ `driver_id` gán sẵn chưa có chuyến giao, tạo bản ghi `deliveries` trạng thái `BROADCASTING`, cập nhật `is_busy` tài xế và ghi `audit_logs` `DEMO_ASSIGNMENT_REPAIRED`, có cờ `DEMO_DRIVER_ORPHAN_V14_MIGRATED`, không động chạm ví/thanh toán).
- Bảng nút thao tác/API: [API_UI_ACTIONS.md](API_UI_ACTIONS.md), [CSV](API_UI_Coverage.csv). Danh sách route: [API_ROUTES.csv](API_ROUTES.csv). Dùng danh sách hiện hành thay cho số “48 API” của bảng yêu cầu ban đầu.

23 bảng: `users`, `restaurants`, `drivers`, `menus`, `food_items`, `orders`, `order_items`, `deliveries`, `payments`, `wallets`, `wallet_transactions`, `customer_cart_items`, `customer_vouchers`, `driver_offers`, `audit_logs`, `platform_fee_settings`, `revoked_tokens`, `uploaded_files`, `driver_location_logs`, `system_configs`, `order_reviews`, `login_attempts`, `payment_intents`.

## Các quy tắc phải thống nhất trong Activity/Sequence/Use Case

| Nội dung | Quy tắc đã thực hiện |
|---|---|
| Khách tự hủy | Chỉ chủ đơn, khi còn PENDING_CONFIRMATION. Gọi lại đơn CANCELLED không hoàn tiền/lượt voucher lần nữa; đã được quán nhận thì 409. |
| Hủy/từ chối/hết hạn | Dùng cùng dịch vụ hủy; hoàn ví với khoản đã thanh toán, ghi REFUND, trả lượt voucher, giải phóng giữ chỗ; audit và thay đổi ví/đơn cùng giao dịch. |
| Đồng thời nhận và hủy | Khóa đơn; một luồng thắng, luồng kia đọc trạng thái mới và từ chối hoặc bỏ qua. Bộ quét không hủy đơn đã được quán nhận sau lúc lập danh sách. |
| Giữ chỗ COD | R = max(0, T − E). E gồm thu nhập giao ròng và thưởng chuyến. Lưu R_saved ở deliveries.cod_reserved_amount; giải phóng đánh dấu cod_reserve_released_at, không ghi đè R_saved. |
| Báo cáo sàn | Trừ voucher_subsidy và driver_bonus_subsidy để ra net_fee_after_subsidies. Đây là phí sau hai khoản trợ giá, không phải lợi nhuận kế toán sau mọi chi phí vận hành. |
| Thu nhập tài xế | commission không gộp tiền thưởng; driver_bonus trả riêng theo chuyến và tổng kỳ. |
| Đăng ký/đăng nhập | Đối tác chờ duyệt không nhận token; login bằng email/SĐT; số lần sai hợp nhất theo user.id. |
| Điều phối lại | Tăng dispatch_generation; đợt mời cũ không tiêu ngân sách mời của đợt mới. Bán kính/thưởng được admin ghi lý do và audit. |
| Danh mục quán | PUT/DELETE thuộc quán từ token. Xóa mềm, chặn nếu còn món active; khóa quán chung với thao tác ghi món để tránh tạo món vào danh mục đang xóa. |
| Thời gian thực | Hủy đơn báo khách, tài xế được gán, phòng bếp đúng quán và admin sau commit. |
| Dọn nền | Tùy chọn worker/CLI; mặc định 30s/lượt, ngưỡng chờ quán 300s từ DB. Xóa intent hết hạn chưa dùng; giữ intent đã dùng. |

Giữ ngưỡng điều phối mặc định 3km/5km, timeout lời mời 30s, tối đa 3 lời mời mỗi đợt, GPS mặc định 10s và geofence 250m, trừ khi admin/DB thay cấu hình. Không ghi “60s” hoặc “8km” thành giá trị mặc định chỉ vì một ví dụ can thiệp dùng chúng.

## Các giới hạn cần mô tả đúng

- Thanh toán VNPAY/MOMO, nạp/rút là sandbox tùy chọn; WALLET trừ số dư nội bộ trực tiếp. Không mô tả đã tích hợp ngân hàng thật, chuyển tiền T+1 hoặc tự động hoàn ngân hàng.
- Kênh WS hiện dùng hub trong tiến trình; triển khai nhiều app worker cần bổ sung shared pub/sub. Advisory lock ở worker bảo trì chỉ điều phối công việc DB, không biến hub WS thành shared bus.
- Có API upload chung, danh sách review, route-history và tải ảnh minh chứng nhưng chưa có nút gọi riêng cho tất cả. Không ghi các màn hình đó là đã có; xem 3 dòng API hỗ trợ trong bảng đối chiếu.
- UI đang dùng GPS thiết bị; không mô tả có nút mô phỏng GPS/OSRM đã bị bỏ ở bản trước.
- Kết quả kiểm thử và giới hạn môi trường nằm trong [TEST_RESULTS.md](TEST_RESULTS.md); không suy ra SLA triển khai từ benchmark ASGI.

Báo cáo Word và sơ đồ người dùng chưa được đính kèm ở lượt này; checklist này chỉ chỉ ra nội dung cần đồng bộ, không khẳng định đã chỉnh các tài liệu đó.

## Bản đồ và popup cập nhật

Leaflet + OSRM, không có ô nhập/hiển thị kinh/vĩ độ trong giao diện. Khách/quán chọn địa điểm hoặc GPS; tài xế định vị thiết bị. Popup nhà hàng có vùng trái 7/10 cuộn thông tin quán rồi thực đơn và vùng phải 3/10 cố định chi tiết món. Có tải ảnh món trực tiếp. Xem [MAPS_AND_IMAGES.md](MAPS_AND_IMAGES.md) cho ngưỡng 15 km quán mẫu và giới hạn tuyến OSRM.
