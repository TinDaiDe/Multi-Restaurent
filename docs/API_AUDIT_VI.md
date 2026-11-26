# Rà soát API và thao tác giao diện — 26/11/2026

Phạm vi: bản `Multi-Restaurent-fixed.zip` đã chỉnh frontend ngày 21/11/2026, đối chiếu ba nhóm góp ý trong tài liệu người dùng gửi. Không dùng lại ZIP cũ đã bị bỏ.

## R3 — màn hình tài xế và chuyến mẫu bất nhất

Bố cục tài xế 3/7, chọn cuốc xem trước và bước nhận/hoàn tất trên cùng MapCanvas. Phân biệt tiền thu tại khách với cước/thu nhập, hiển thị hoa hồng/thưởng và quãng đường. Chuyến hiện tại phải có Delivery khớp tài xế, còn hoạt động/chưa quyết toán. Thiếu/sai phiên được trả qua assignment_issues và không cho nhận thêm. Migration 014 sửa hẹp đúng đơn demo 087 thiếu phiên, giữ tiền/ví/chuyến hợp lệ; seed mới không tự gán cuốc. Hai thao tác cục bộ mới đã bổ sung vào bảng UI, tổng 121 dòng; số route vẫn 77 HTTP + 4 WS. Xem docs/HUONG_DAN_R3.md và tests/test_driver_console.py, tests/browser_driver_console.py.

## Giao diện r2 và xác định đúng bản chạy

Bản 2026.11.26-r2 thêm URL JS/CSS theo hash, HTML no-store, nhãn phiên bản ở mọi actor, runner in đường dẫn nguồn, tên/mã quán trên bảng đơn và script chỉ đọc đối chiếu tài khoản/đơn. Bỏ timer 5 giây luôn chạy ở tài xế; dùng sự kiện WebSocket, an toàn 30 giây khi LIVE, fallback 5 giây khi mất kết nối. Marker SVG, tuyến có viền, thanh công cụ/zoom được sửa. Popup 7/3 và bộ chọn địa chỉ đã được kiểm từ mã nguồn giải nén của ZIP. Không thể xác định nguyên nhân trên máy người dùng là cache hay server chạy bản khác nếu chưa quan sát máy đó.

## Bổ sung bản đồ và ảnh ngày 26/11

Xem [MAPS_AND_IMAGES.md](MAPS_AND_IMAGES.md): Leaflet giữ zoom khi polling/GPS, OSRM vẽ tuyến đường bộ, bộ chọn địa chỉ thay ô tọa độ cho khách/quán, file upload ảnh trực tiếp và popup nhà hàng 7/3. Quán mẫu được nâng một lần lên 15 km qua migration 013; giữ vùng giao tùy chỉnh. Không dùng Google Maps. Thêm 4 GET API common/maps: config/search/reverse/route. Trình duyệt kiểm đường lỗi không tạo đoạn thẳng giả và nút tải lại tuyến.

## Danh sách giao tiếp hiện hành

**77 thao tác HTTP API + 4 WebSocket**, **20 trang HTML**, **23 bảng ứng dụng**. Có **121 dòng đối chiếu thao tác/hỗ trợ**, bao gồm các nút dùng chung endpoint và thao tác chỉ ở giao diện.

- [Bảng theo từng nút, trang, payload, điều kiện và vị trí code](API_UI_ACTIONS.md).
- [Bảng CSV mở Excel](API_UI_Coverage.csv).
- [Toàn bộ route](API_ROUTES.csv) và [OpenAPI JSON](openapi.json).

Nhãn “đã nối API” được kiểm từ code handler và contract; không đồng nghĩa đã kiểm mọi tổ hợp dữ liệu. Các luồng đã chạy trên trình duyệt/API được liệt kê trong [TEST_RESULTS.md](TEST_RESULTS.md).

## Kết quả sửa theo ba nhóm

| Mục | Kết quả trong mã nguồn | Bằng chứng chính |
|---|---|---|
| A1 — Thưởng chuyến và hoa hồng | Báo cáo thêm driver_bonus_subsidy và net_fee_after_subsidies; giữ net_fee_after_vouchers cho tương thích. Thu nhập tài xế tách driver_bonus khỏi commission; dùng tiền thu nhập đã ghi sổ để khớp rounding. Frontend admin/tài xế hiển thị riêng. | Routers/DriverAPI.py; app/services/admin.py; test_driver_bonus_is_separate_from_commission_and_platform_subsidy |
| A2 — Hoàn lượt voucher | release_voucher_usage khóa voucher, giảm không dưới 0. Luồng khách/admin/quán/tự hết hạn dùng cùng transaction hủy; trạng thái terminal ngăn hoàn trùng. | app/services/vouchers.py; cancellation.py; test_all_cancellation_paths_restore_voucher_once (8 tổ hợp) |
| A3 — Token và đăng nhập | Chỉ cấp token khi ACTIVE. Đối tác chờ duyệt trả approval_required và token null. Bỏ login bằng tên hiển thị; khóa sai theo cả định danh băm và user.id; khóa dòng để số lần sai đồng thời không bị mất. Login thành công xóa bộ đếm của email/SĐT tài khoản. | Routers/AuthAPI.py; app/services/login_guard.py; test_pending_registration_has_no_tokens; test_login_names_rejected_and_email_phone_share_lockout |
| A4 — Khóa DB và WS hủy | Hợp nhất dịch vụ hủy, khóa Order → User tài xế → Driver → Delivery → Payment → Voucher → Wallet. Voucher trước Wallet khớp checkout; nhiều ví khóa theo user ID. Sau commit báo khách, driver TRIP_UPDATED, bếp ORDER_UPDATED đúng quán và admin. | cancellation.py; order_events.py; test_cancel_notifies_kitchen_driver_customer_admin_after_commit; test_customer_cancel_pushes_real_kitchen_websocket; tests/test_operations_concurrency.py |
| B5 — payment_intents ở công cụ DB/ORM | Thêm vào rollback, expected_tables và export PaymentIntent; toàn bộ 23 model được export. | app/model/__init__.py; migrations/run_migration.py; rollback_core_entities.sql |
| B6 — Intent WALLET thừa | Sandbox token chỉ nhận VNPAY/MOMO. WALLET trừ ví khi checkout, không tạo intent. Schema và PaymentService đều chặn phương thức ngoài hai cổng này. | Routers/WalletAPI.py; app/services/payments.py; test_wallet_never_creates_gateway_intent_and_disabled_sandbox_returns_501 |
| B7 — PostGIS và retry | eligible dùng ST_DWithin/ST_Distance, lọc GPS/trạng thái/ví tại DB và limit 100. Thêm dispatch_generation vào Order/DriverOffer; redispatch tạo đợt mới; cả quét kéo và phát đẩy chỉ đếm offer trong thế hệ hiện tại. | app/services/interventions.py; driver.py; migration 012; test_eligible_uses_postgis_and_redispatch_starts_new_budget |
| B8 — Test mặc định | Fixture sandbox tự bật đúng cờ; có test riêng xác nhận 501 khi tắt. Test cũ được cập nhật để đối tác đăng nhập sau duyệt và WALLET không dùng token cổng. | tests/test_complete_platform_features.py; test_second_api_audit.py; test_e2e_full_workflow.py; browser_workflow.py |
| C9 — Khách tự hủy | Thêm POST /api/v1/customer/orders/{order_id}/cancel. Kiểm tra chủ đơn dưới khóa, chỉ cho PENDING_CONFIRMATION, 409 sau quán nhận; hoàn ví/voucher/audit. Thêm nút ở lịch sử và tracking. | Routers/CustomerAPI.py; app/services/customer.py; customer-layout.js; test_customer_cancel_ownership_and_confirmation_race_guard; test_customer_cancel_racing_merchant_accept_has_one_winner |
| C10 — Dọn định kỳ, danh mục, tra cứu, repo | Thêm worker/CLI bảo trì và biến cấu hình Docker. Thêm PUT/DELETE danh mục + nút thêm/sửa/xóa. GET merchant/orders có ngày/trạng thái/phân trang + form UI. Xóa 7 file log/snapshot/hướng dẫn phát hành khỏi source và 6 modal prototype không được dùng. Cập nhật checklist 23 bảng/77 giao tiếp. | maintenance.py; scripts/run_maintenance.py; Restaurant.py; merchant.py; restaurant-portal.js; tests/test_second_api_audit.py; browser_second_api_audit.py |

Còn phát hiện và sửa lỗi nút “Lọc đơn hàng” mới bị handler click chung vô hiệu hóa trước khi form submit. Handler hiện chỉ chặn các nút thao tác đơn/trang; kiểm browser xác nhận truy vấn status và phân trang được gửi đúng.

## Các API mới và mở rộng frontend

| Thao tác | API | Ràng buộc |
|---|---|---|
| Khách hủy đơn | POST /api/v1/customer/orders/{order_id}/cancel | reason tùy chọn; chủ đơn; còn chờ xác nhận; idempotent khi đã CANCELLED |
| Quán sửa danh mục | PUT /api/v1/merchant/categories/{category_id} | name, description, display_order; đúng quán; tên không trùng |
| Quán xóa danh mục | DELETE /api/v1/merchant/categories/{category_id} | đúng quán; không còn món active; xóa mềm |
| Quán tra cứu/phân trang đơn | GET /api/v1/merchant/orders | status=ACTIVE/enum, from_date, to_date, page, page_size 1..100; khoảng ngày tối đa 367 ngày |

## Các API có sẵn nhưng chưa có nút riêng

Upload và hiển thị ảnh đã nối vào form món/quán/hồ sơ ở đợt 26/11. Còn ba API hỗ trợ chưa có nút riêng: đọc danh sách nhận xét nhà hàng, route-history độc lập (tracking đã có breadcrumbs), tải ảnh minh chứng giao hàng. Bảng CSV phân biệt rõ các mục này.

## Nâng cấp và vận hành

Database đã có 011 cần chạy **python migrations/run_migration.py --audit** (012 và 013) trước khi chạy mã nguồn mới. Migration 012 cộng thêm hai cột thế hệ điều phối và index; không thêm bảng, không seed lại. Giữ `.env` và ảnh cũ.

Dọn nền mặc định tắt để không âm thầm thay đổi đơn khi nâng cấp. Bật ENABLE_BACKGROUND_MAINTENANCE=true (30s/lượt), hoặc chạy scripts/run_maintenance.py --interval 30. Ngưỡng hết hạn lấy từ DB, mặc định 300s. Chỉ xóa payment intent quá hạn chưa dùng; intent đã dùng giữ lại cho đối soát. Audit dùng admin đang hoạt động được cấu hình hoặc admin đầu tiên. CLI --once chạy được một chu kỳ khi cần.

Voucher của các đơn **đã hủy từ trước bản vá** không được tự giảm lại hàng loạt: dữ liệu cũ không ghi dấu đã hoàn lượt, nên cần đối soát trước khi sửa để tránh trả lượt lần hai.

Phí sau trợ giá/thưởng không phải lợi nhuận cuối sau mọi chi phí. Payment gateway/ngân hàng còn là sandbox. Hub WS đang trong tiến trình, cần shared pub/sub nếu chạy nhiều app worker. Không sửa báo cáo Word/sơ đồ vì không có các file đó trong lượt này.
