# Nút thao tác và API hiện hành

Đối chiếu ngày 26/11/2026: 77 thao tác HTTP API + 4 WebSocket; 121 dòng thao tác/hỗ trợ. Số dòng thao tác lớn hơn số API vì nhiều nút dùng chung endpoint.

Đã đối chiếu mã nguồn giao diện với route/contract. Kiểm thử tự động bao phủ các luồng được ghi trong báo cáo; không hiểu “đã nối API” là đã kiểm thử mọi tổ hợp dữ liệu của từng nút.

## Dùng chung

| Trang | Nút / thao tác | API | Dữ liệu và điều kiện | Mức nối | Mã nguồn |
|---|---|---|---|---|---|
| Mọi trang | Đăng nhập / đăng nhập nhanh | POST /api/v1/auth/login | username = email hoặc SĐT; password; hỗ trợ form/JSON | Đã nối API | public/static/js/auth-portal.js:112 |
| Mọi trang | Tạo tài khoản | POST /api/v1/auth/register | full_name; email; phone; password; role. Đối tác chờ duyệt không được cấp token | Đã nối API | public/static/js/auth-portal.js:205 |
| Mọi trang | Đăng xuất | POST /api/v1/auth/logout | Bearer access + refresh_token; xóa phiên sau kết quả | Đã nối API | public/static/js/auth-portal.js |
| Mọi trang | Mở/đóng hộp đăng nhập và đăng ký | Không gọi API riêng | Không có API; dialog và focus | Xử lý giao diện/điều hướng | public/static/js/auth-portal.js:105 |
| Mọi trang | Gia hạn phiên tự động | POST /api/v1/auth/refresh | refresh_token; một lần refresh dùng chung cho các 401; retry một lần | Đã nối API | public/static/js/api-client.js:22 |
| Mọi trang | Đóng hộp thoại / thông báo lỗi | Không gọi API riêng | Xử lý dialog/toast; không phát sinh endpoint mới | Xử lý giao diện/điều hướng | public/static/js/api-client.js:200 |

## Khách hàng

| Trang | Nút / thao tác | API | Dữ liệu và điều kiện | Mức nối | Mã nguồn |
|---|---|---|---|---|---|
| / | Tải danh sách món / tìm kiếm | GET /api/v1/customer/dishes/recommended | q; page; limit=12 | Đã nối API | public/static/js/customer-home.js:85 |
| / | Chọn danh mục món | GET /api/v1/customer/dishes/recommended | category; đặt lại page=1 | Đã nối API | public/static/js/customer-home.js:25 |
| / | Sắp xếp món | GET /api/v1/customer/dishes/recommended | sort=popular/price/rating | Đã nối API | public/static/js/customer-home.js:85 |
| / | Trước / sau trang món | GET /api/v1/customer/dishes/recommended | page; giữ bộ lọc hiện tại | Đã nối API | public/static/js/customer-home.js:36 |
| / | Tải quán nổi bật | GET /api/v1/customer/restaurants/featured | limit=6 | Đã nối API | public/static/js/customer-home.js:72 |
| / | Chọn món để xem / chọn món trong thực đơn nhúng | GET /api/v1/customer/dishes/{dish_id} | dish_id thực từ server | Đã nối API | public/static/js/customer-home.js:138 |
| / | Chi tiết nhà hàng / mở popup | GET /api/v1/customer/restaurants/{restaurant_id}/menu | Popup 7/3; thông tin quán ở trên thực đơn; chọn món cập nhật chi tiết bên phải | Đã nối API | public/static/js/customer-home.js:152 |
| / | Đóng khung món trên điện thoại | Không gọi API riêng | Đóng bottom sheet; khôi phục focus thẻ món | Xử lý giao diện/điều hướng | public/static/js/customer-home.js:152 |
| / | Bấm tên quán nổi bật | Không gọi API riêng | Điều hướng /restaurant/{id}; trang đích tải API thực đơn | Xử lý giao diện/điều hướng | public/static/js/customer-home.js:72 |
| /; /restaurant/{id}; /cart | Chọn size/topping; đổi số lượng/ghi chú trong form | Không gọi API riêng | Kiểm tra form và xem trước tiền; server tính lại khi ghi giỏ | Xử lý giao diện/điều hướng | public/static/js/customer-layout.js:1 |
| /; /restaurant/{id}; /cart | Thêm vào giỏ | POST /api/v1/customer/cart/items | dish_id; quantity; selected_toppings; note | Đã nối API | public/static/js/customer-layout.js:1 |
| /; /restaurant/{id}; /cart | Lưu chỉnh sửa món trong giỏ | PUT /api/v1/customer/cart/items/{item_id} | quantity; selected_toppings; note | Đã nối API | public/static/js/customer-layout.js:1 |
| /; /restaurant/{id}; /cart | Xác nhận đổi quán / xóa giỏ hiện tại | DELETE /api/v1/customer/cart | Chỉ sau xác nhận đổi quán hoặc xóa giỏ | Đã nối API | public/static/js/customer-layout.js:1 |
| /; /restaurant/{id}; /cart | Xem thực đơn trang quán | GET /api/v1/customer/restaurants/{restaurant_id}/menu | Thông tin quán; nhóm món; tình trạng bán | Đã nối API | public/static/js/customer-layout.js:149 |
| /; /restaurant/{id}; /cart | Tùy biến & thêm trên trang quán | GET /api/v1/customer/dishes/{dish_id} | Tải chi tiết rồi mở DishPicker | Đã nối API | public/static/js/customer-layout.js:149 |
| /; /restaurant/{id}; /cart | Bấm danh mục trên trang quán | Không gọi API riêng | Cuộn tới anchor; không gọi API riêng | Xử lý giao diện/điều hướng | public/static/js/customer-layout.js:149 |
| /cart; ngăn giỏ dùng chung | Xem giỏ / cập nhật badge | GET /api/v1/customer/cart | Giỏ theo Bearer của người dùng | Đã nối API | public/static/js/customer-layout.js:162 |
| /cart; ngăn giỏ dùng chung | Nút + / − số lượng giỏ | PUT /api/v1/customer/cart/items/{item_id} | quantity mới; server kiểm tra 1..99 | Đã nối API | public/static/js/customer-layout.js:162 |
| /cart; ngăn giỏ dùng chung | Xóa một món | DELETE /api/v1/customer/cart/items/{item_id} | Kiểm tra quyền sở hữu item | Đã nối API | public/static/js/customer-layout.js:162 |
| /cart; ngăn giỏ dùng chung | Xóa sạch giỏ | DELETE /api/v1/customer/cart | Chỉ giỏ của khách hiện tại | Đã nối API | public/static/js/customer-layout.js:162 |
| /cart; ngăn giỏ dùng chung | Sửa tùy chọn món trong giỏ | GET /api/v1/customer/dishes/{dish_id} | Tải lại lựa chọn hiện hành trước PUT item | Đã nối API | public/static/js/customer-layout.js:162 |
| /cart; ngăn giỏ dùng chung | Mở/đóng ngăn giỏ / sang thanh toán | Không gọi API riêng | Mở drawer hoặc điều hướng /checkout | Xử lý giao diện/điều hướng | public/static/js/customer-layout.js:545 |
| /checkout | Tải người nhận / sổ địa chỉ | GET /api/v1/customer/profile | Chọn địa chỉ đã lưu | Đã nối API | public/static/js/customer-layout.js:196 |
| /checkout | Tải mã ưu đãi | GET /api/v1/customer/vouchers | Voucher còn hiệu lực; chỉ đọc | Đã nối API | public/static/js/customer-layout.js:196 |
| /checkout | Chọn địa chỉ / áp voucher / tính lại giá | POST /api/v1/customer/checkout/quote | delivery_address; voucher_code; preview không chiếm lượt | Đã nối API | public/static/js/customer-layout.js:226 |
| /checkout | Lấy vị trí hiện tại / chọn địa điểm | Không gọi API riêng | GPS hoặc bộ chọn bản đồ; tọa độ ẩn; có thể bị từ chối quyền | Xử lý giao diện/điều hướng | public/static/js/customer-layout.js |
| /checkout | Thanh toán VNPAY/MOMO sandbox | POST /api/v1/payments/sandbox/token | amount khớp quote; payment_method VNPAY/MOMO; cần cờ sandbox | Đã nối API | public/static/js/customer-layout.js |
| /checkout | Xác nhận đặt đơn | POST /api/v1/customer/orders | delivery_address; recipient_name/phone; payment_method; voucher_code; note; gateway token nếu có. WALLET trừ ví trực tiếp | Đã nối API | public/static/js/customer-layout.js:196 |
| /tracking/{id} | Mở / tải lại theo dõi đơn | GET /api/v1/customer/orders/{order_id}/tracking | Đơn của khách; polling dự phòng | Đã nối API | public/static/js/customer-layout.js:290 |
| /tracking/{id} | Theo dõi đơn và GPS trực tuyến | WS /ws/orders/{order_id}/tracking | Frame đầu token; đóng khi terminal | Đã nối API | public/static/js/customer-layout.js:290 |
| /tracking/{id} | Hủy đơn ở màn theo dõi | POST /api/v1/customer/orders/{order_id}/cancel | reason mặc định hoặc nhập; chỉ PENDING_CONFIRMATION; lặp CANCELLED không hoàn trùng | Đã nối API | public/static/js/customer-layout.js:276 |
| /tracking/{id} | Gọi tài xế | Không gọi API riêng | tel: từ thông tin tài xế; không có REST API mới | Xử lý giao diện/điều hướng | public/static/js/customer-layout.js:290 |
| /order-history | Lọc trạng thái / phân trang lịch sử | GET /api/v1/customer/orders | status; page; page_size=10 | Đã nối API | public/static/js/customer-layout.js:350 |
| /order-history | Chi tiết & hóa đơn | GET /api/v1/customer/orders/{order_id} | Món snapshot; người nhận; khoản thanh toán; lý do hủy | Đã nối API | public/static/js/customer-layout.js:350 |
| /order-history | Hủy đơn chờ xác nhận | POST /api/v1/customer/orders/{order_id}/cancel | reason; owner check; 409 nếu quán đã nhận | Đã nối API | public/static/js/customer-layout.js:276 |
| /order-history | Đặt lại món | GET /api/v1/customer/orders/{order_id} | Đọc món cũ; đọc giỏ; xác nhận xóa nếu cần rồi POST từng cart item; giá mới tính từ server | Đã nối API | public/static/js/customer-layout.js:350 |
| /order-history | Gửi đánh giá | POST /api/v1/customer/orders/{order_id}/review | restaurant_rating; driver_rating; comment; chỉ đơn hoàn tất và đánh giá một lần | Đã nối API | public/static/js/customer-layout.js:350 |
| /order-history | Theo dõi từ lịch sử | Không gọi API riêng | Điều hướng /tracking/{id}; ẩn với đơn kết thúc | Xử lý giao diện/điều hướng | public/static/js/customer-layout.js:350 |
| /profile | Tải hồ sơ và sổ địa chỉ | GET /api/v1/customer/profile | Chủ tài khoản | Đã nối API | public/static/js/customer-layout.js:436 |
| /profile | Lưu hồ sơ / sổ địa chỉ | PUT /api/v1/customer/profile | full_name; phone; addresses; không sửa email | Đã nối API | public/static/js/customer-layout.js:436 |
| /profile | Thêm/xóa địa chỉ / chọn mặc định | Không gọi API riêng | Chỉnh form cục bộ; chỉ lưu server khi Lưu hồ sơ | Xử lý giao diện/điều hướng | public/static/js/customer-layout.js:442 |
| /profile | Xem ví và giao dịch gần nhất | GET /api/v1/wallet/me | Ví khách; 25 giao dịch gần nhất | Đã nối API | public/static/js/customer-layout.js:436 |
| /profile | Nạp sandbox | POST /api/v1/wallet/topup | amount; cần ENABLE_SANDBOX_WALLET=true; không chuyển tiền ngân hàng | Đã nối API | public/static/js/customer-layout.js:436 |
| /profile | Rút sandbox | POST /api/v1/wallet/withdraw | amount; chặn vượt số dư khả dụng; cần cờ sandbox | Đã nối API | public/static/js/customer-layout.js:436 |
| /; /restaurant/{id} | Đọc thông tin và thực đơn quán trong popup | GET /api/v1/customer/restaurants/{restaurant_id}/menu | Ảnh quán; địa chỉ; giờ phục vụ; số điện thoại; thực đơn cuộn riêng phía trái | Đã nối API | public/static/js/customer-layout.js:93 |
| /; /restaurant/{id} | Chọn món trong popup nhà hàng | GET /api/v1/customer/dishes/{dish_id} | Tải tùy biến/giá; hiển thị cố định phía phải và cập nhật món ở trang chủ | Đã nối API | public/static/js/customer-layout.js:122 |
| /; /restaurant/{id} | Chọn danh mục / trở lại thực đơn trên điện thoại | Không gọi API riêng | Cuộn danh mục bên trái; trên điện thoại chuyển giữa menu và chi tiết, không rời popup | Xử lý giao diện/điều hướng | public/static/js/customer-layout.js:109 |

## Nhà hàng

| Trang | Nút / thao tác | API | Dữ liệu và điều kiện | Mức nối | Mã nguồn |
|---|---|---|---|---|---|
| /restaurant/orders | Tải / lọc trạng thái, ngày / phân trang đơn quán | GET /api/v1/merchant/orders | status=ACTIVE hoặc enum; from_date; to_date; page; page_size=20 | Đã nối API | public/static/js/restaurant-portal.js:16 |
| /restaurant/orders | Nhận đơn | PATCH /api/v1/merchant/orders/{order_id}/status | status=PREPARING; khóa đơn trước khi chuyển | Đã nối API | public/static/js/restaurant-portal.js:16 |
| /restaurant/orders | Từ chối đơn | PATCH /api/v1/merchant/orders/{order_id}/status | status=REJECTED; reason; hoàn ví/lượt voucher và báo các bên | Đã nối API | public/static/js/restaurant-portal.js:16 |
| /restaurant/orders | Món đã sẵn sàng | POST /api/v1/merchant/orders/{order_id}/ready | Chỉ trạng thái hợp lệ; kích hoạt điều phối | Đã nối API | public/static/js/restaurant-portal.js:16 |
| /restaurant/orders | Nhận cập nhật bếp tự động | WS /ws/restaurant/orders | Frame token merchant; chỉ phòng quán của chủ; polling dự phòng | Đã nối API | public/static/js/restaurant-portal.js:76 |
| /restaurant/menu | Tải thực đơn quản lý | GET /api/v1/merchant/dishes | Món thuộc quán hiện tại | Đã nối API | public/static/js/restaurant-portal.js:105 |
| /restaurant/menu | Tải danh mục | GET /api/v1/merchant/categories | Tên; thứ tự; số món còn hoạt động | Đã nối API | public/static/js/restaurant-portal.js:105 |
| /restaurant/menu | Thêm danh mục | POST /api/v1/merchant/categories | name; description; display_order | Đã nối API | public/static/js/restaurant-portal.js:110 |
| /restaurant/menu | Sửa danh mục | PUT /api/v1/merchant/categories/{category_id} | name; description; display_order; chặn tên trùng trong quán | Đã nối API | public/static/js/restaurant-portal.js:110 |
| /restaurant/menu | Xóa danh mục | DELETE /api/v1/merchant/categories/{category_id} | Xóa mềm; 409 nếu còn FoodItem active; kiểm tra chủ quán | Đã nối API | public/static/js/restaurant-portal.js:110 |
| /restaurant/menu | Thêm món / lưu món mới | POST /api/v1/merchant/dishes | menu_id; name; price; image_url; options_schema; is_available; prep_time_minutes | Đã nối API | public/static/js/restaurant-portal.js:110 |
| /restaurant/menu | Lưu sửa món | PUT /api/v1/merchant/dishes/{dish_id} | Thông tin món và cấu hình size/topping đã kiểm tra | Đã nối API | public/static/js/restaurant-portal.js:110 |
| /restaurant/menu | Khóa món / mở bán | PATCH /api/v1/merchant/dishes/{dish_id}/availability | is_available boolean | Đã nối API | public/static/js/restaurant-portal.js:110 |
| /restaurant/menu | Xóa món | DELETE /api/v1/merchant/dishes/{dish_id} | Xóa mềm; giữ snapshot món trong đơn cũ | Đã nối API | public/static/js/restaurant-portal.js:110 |
| /restaurant/menu | Thêm/xóa nhóm, lựa chọn size/topping | Không gọi API riêng | Form cục bộ; tuần tự hóa options_schema khi Lưu món | Xử lý giao diện/điều hướng | public/static/js/restaurant-portal.js:148 |
| /restaurant/store-info; /restaurant/revenue | Tải hồ sơ quán | GET /api/v1/merchant/profile | Quán từ token chủ | Đã nối API | public/static/js/restaurant-portal.js:181 |
| /restaurant/store-info; /restaurant/revenue | Lưu quán / giờ mở cửa / vị trí / mở nhận đơn | PUT /api/v1/merchant/profile | name; phone; address; latitude; longitude; open_time; close_time; is_open; radius; prep_time | Đã nối API | public/static/js/restaurant-portal.js:181 |
| /restaurant/store-info; /restaurant/revenue | Lọc lịch sử & doanh thu | GET /api/v1/merchant/analytics/revenue | from_date; to_date; shift; số liệu bán và ví quán | Đã nối API | public/static/js/restaurant-portal.js:206 |

## Tài xế

| Trang | Nút / thao tác | API | Dữ liệu và điều kiện | Mức nối | Mã nguồn |
|---|---|---|---|---|---|
| /driver/order-board; /driver/delivery-active | Bật/tắt trực tuyến | PATCH /api/v1/driver/status | is_online boolean | Đã nối API | public/static/js/driver-portal.js:14 |
| /driver/order-board; /driver/delivery-active | Đọc cấu hình GPS/điều phối | GET /api/v1/driver/dispatch-config | Tự tải; không có nút cấu hình cho tài xế | Đã nối API | public/static/js/driver-portal.js:10 |
| /driver/order-board; /driver/delivery-active | Tải lời mời / cuốc đang chạy / trạng thái ví | GET /api/v1/driver/orders/current | trip cần phiên giao khớp tài xế; assignment_issues khi dữ liệu lỗi; WebSocket + đồng bộ 30s / dự phòng 5s | Đã nối API | public/static/js/driver-portal.js:38 |
| /driver/order-board; /driver/delivery-active | Theo dõi vị trí thiết bị | Không gọi API riêng | watchPosition trình duyệt; không giả GPS production | Xử lý giao diện/điều hướng | public/static/js/driver-portal.js:158 |
| /driver/order-board; /driver/delivery-active | Gửi vị trí GPS định kỳ | POST /api/v1/driver/location | latitude; longitude; optional heading/speed_kmh/accuracy_m | Đã nối API | public/static/js/driver-portal.js:164 |
| /driver/order-board; /driver/delivery-active | Nhận lời mời / cập nhật cuốc qua WS | WS /ws/driver/live | Token frame đầu; NEW_OFFER/TRIP_UPDATED; GPS_UPDATE tùy chọn | Đã nối API | public/static/js/driver-portal.js:24 |
| /driver/order-board; /driver/delivery-active | Nhận / từ chối cuốc | POST /api/v1/driver/orders/{order_id}/response | action=ACCEPT/DECLINE; mời còn hạn; recheck quyền và ký quỹ | Đã nối API | public/static/js/driver-portal.js:107 |
| /driver/order-board; /driver/delivery-active | Đã tới quán | PATCH /api/v1/driver/orders/{order_id}/step | step=ARRIVED_AT_STORE; đơn và phiên giao khớp tài xế; chỉ chuyến đang hoạt động | Đã nối API | public/static/js/driver-portal.js:124 |
| /driver/order-board; /driver/delivery-active | Đã lấy món | PATCH /api/v1/driver/orders/{order_id}/step | step=PICKED_UP; quán đã ready và tài xế đã đến | Đã nối API | public/static/js/driver-portal.js:124 |
| /driver/order-board; /driver/delivery-active | Hoàn tất giao hàng / gửi ảnh minh chứng | POST /api/v1/driver/orders/{order_id}/complete | Multipart cod_collected; proof; xác nhận COD hoặc ảnh trả trước; quyết toán một lần | Đã nối API | public/static/js/driver-portal.js:86 |
| /driver/order-board; /driver/delivery-active | Gọi quán / gọi khách | Không gọi API riêng | Liên kết tel:; không phát sinh API | Xử lý giao diện/điều hướng | public/static/js/driver-portal.js |
| /driver/earnings | Lọc ngày / phân trang chuyến và thu nhập | GET /api/v1/driver/earnings | from_date; to_date; page; tách commission và driver_bonus | Đã nối API | public/static/js/driver-portal.js:196 |
| /driver/earnings | Xem ví tài xế | GET /api/v1/wallet/me | balance; locked_balance; available; transactions | Đã nối API | public/static/js/driver-portal.js:196 |
| /driver/earnings | Nạp tiền sandbox | POST /api/v1/wallet/topup | amount; mở quyền COD nếu đủ ngưỡng; cần cờ sandbox | Đã nối API | public/static/js/driver-portal.js:196 |
| /driver/earnings | Rút tiền sandbox | POST /api/v1/wallet/withdraw | amount <= available; không rút tiền đang giữ chỗ | Đã nối API | public/static/js/driver-portal.js:196 |
| /driver/order-board; /driver/delivery-active | Tải tuyến đường bộ tham khảo | GET /api/v1/common/maps/route | from_latitude; from_longitude; to_latitude; to_longitude; OSRM; cache; không nối đường thẳng khi lỗi | Đã nối API | public/static/js/driver-portal.js:183 |
| /driver/order-board; /driver/delivery-active | Phóng to / thu nhỏ / xem toàn tuyến / về vị trí của tôi | Không gọi API riêng | Giữ zoom khi polling/GPS; thay khung nhìn khi người dùng chọn hoặc đổi cuốc | Xử lý giao diện/điều hướng | public/static/js/driver-portal.js:63 |
| /driver/order-board; /driver/delivery-active | Lấy lại GPS thiết bị | Không gọi API riêng | Geolocation trình duyệt; tự gửi location endpoint; không nhập kinh/vĩ độ bằng tay | Xử lý giao diện/điều hướng | public/static/js/driver-portal.js:151 |
| /driver/order-board; /driver/delivery-active | Chọn cuốc để xem trước bản đồ và điểm lấy/giao | Không gọi API riêng | Chọn offer còn hạn trong dữ liệu đã tải; preview không gán tài xế; giữ nguyên bản đồ | Xử lý giao diện/điều hướng | public/static/js/driver-portal.js:75 |
| /driver/order-board; /driver/delivery-active | Xem chi tiết tiền cước / hoa hồng / thưởng / thu nhập | Không gọi API riêng | Hiển thị snapshot phí của đơn; phân biệt tiền thu tại khách và thu nhập; tuyến OSRM không đổi cước | Xử lý giao diện/điều hướng | public/static/js/driver-portal.js:124 |

## Quản trị viên

| Trang | Nút / thao tác | API | Dữ liệu và điều kiện | Mức nối | Mã nguồn |
|---|---|---|---|---|---|
| /admin/dashboard | Xem báo cáo / lọc kỳ | GET /api/v1/admin/reports/overview | from_date; to_date; GMV/hoa hồng/voucher/driver_bonus/net_fee_after_subsidies | Đã nối API | public/static/js/admin-portal.js:25 |
| /admin/users | Tìm tài khoản / lọc vai trò / phân trang | GET /api/v1/admin/users | q; role; page; page_size=15 | Đã nối API | public/static/js/admin-portal.js:63 |
| /admin/users | Lưu thay đổi vai trò | PATCH /api/v1/admin/users/{user_id}/role | role; reason; chặn tài khoản đã giao dịch và admin | Đã nối API | public/static/js/admin-portal.js:63 |
| /admin/users | Duyệt / khóa tài khoản | PATCH /api/v1/admin/users/{user_id}/status | status; reason; đối tác cần hồ sơ; không khóa admin qua route này | Đã nối API | public/static/js/admin-portal.js:63 |
| /admin/orders-monitor | Lọc loại đơn bất thường / phân trang | GET /api/v1/admin/orders/incidents | kind; page; page_size=15 | Đã nối API | public/static/js/admin-portal.js:114 |
| /admin/orders-monitor | Quét đơn chờ xác nhận quá hạn | POST /api/v1/admin/orders/auto-expire-pending | Ngưỡng mặc định 300s từ system_configs; recheck trạng thái dưới khóa | Đã nối API | public/static/js/admin-portal.js:118 |
| /admin/orders-monitor | Chi tiết & can thiệp | GET /api/v1/admin/orders/{order_id} | ID thực; trả món/payment/driver_id; đơn terminal chỉ đọc | Đã nối API | public/static/js/admin-portal.js |
| /admin/orders-monitor | Tải tài xế đủ điều kiện | GET /api/v1/admin/orders/{order_id}/eligible-drivers | PostGIS; GPS mới; bán kính; active; online; không bận; ký quỹ | Đã nối API | public/static/js/admin-portal.js:144 |
| /admin/orders-monitor | Gán tài xế | POST /api/v1/admin/orders/{order_id}/assign-driver | driver_id; reason; recheck và giữ ký quỹ như driver ACCEPT | Đã nối API | public/static/js/admin-portal.js:148 |
| /admin/orders-monitor | Điều phối lại / thưởng chuyến | POST /api/v1/admin/orders/{order_id}/redispatch | radius_km; bonus; reason; đợt mời mới; không gán lại sau lấy món | Đã nối API | public/static/js/admin-portal.js:148 |
| /admin/orders-monitor | Hủy đơn cưỡng chế | POST /api/v1/admin/orders/{order_id}/cancel | reason; hoàn ví/lượt voucher/giữ chỗ; không hủy đơn đã quyết toán | Đã nối API | public/static/js/admin-portal.js |
| /admin/audit-logs; /admin/billing-config | Lọc nhật ký / phân trang | GET /api/v1/admin/audit-logs | action; page; page_size | Đã nối API | public/static/js/admin-portal.js |
| /admin/audit-logs; /admin/billing-config | Tải cấu hình phí | GET /api/v1/admin/settings/fees | version và biểu phí hiện hành | Đã nối API | public/static/js/admin-portal.js |
| /admin/audit-logs; /admin/billing-config | Lưu biểu phí | PUT /api/v1/admin/settings/fees | version; biểu phí; hoa hồng; 409 khi stale version | Đã nối API | public/static/js/admin-portal.js:231 |
| /admin/audit-logs; /admin/billing-config | Tải voucher | GET /api/v1/admin/vouchers | Lượt đã dùng đã hoàn lại khi hủy/từ chối | Đã nối API | public/static/js/admin-portal.js |
| /admin/audit-logs; /admin/billing-config | Tạo voucher | POST /api/v1/admin/vouchers | code; discount_type; amount; min_subtotal; usage_limit | Đã nối API | public/static/js/admin-portal.js:252 |
| /admin/audit-logs; /admin/billing-config | Bật/tắt voucher | PATCH /api/v1/admin/vouchers/{code} | is_active | Đã nối API | public/static/js/admin-portal.js:282 |
| /admin/dispatch-monitor | Tải đội xe và điểm nóng / các trang dữ liệu bản đồ | GET /api/v1/admin/dispatch/map | page; page_size=500; chỉ tài xế online; tự tải các trang | Đã nối API | public/static/js/admin-portal.js:327 |
| /admin/dispatch-monitor | Nhận thay đổi điều phối trực tuyến | WS /ws/admin/dispatch-map | Frame đầu token admin; MAP_SNAPSHOT và events; polling dự phòng | Đã nối API | public/static/js/admin-portal.js:380 |
| /admin/dispatch-monitor | Kéo/zoom bản đồ / marker | Không gọi API riêng | Leaflet phía trình duyệt; tile server bên ngoài; không là API nghiệp vụ | Xử lý giao diện/điều hướng | public/static/js/admin-portal.js |

## Bản đồ & ảnh

| Trang | Nút / thao tác | API | Dữ liệu và điều kiện | Mức nối | Mã nguồn |
|---|---|---|---|---|---|
| Đặt hàng; hồ sơ; thông tin quán; tài xế | Tải cấu hình bản đồ | GET /api/v1/common/maps/config | Công khai; Leaflet + OpenStreetMap; không cần API key | Đã nối API | public/static/js/location-tools.js:3 |
| Đặt hàng; hồ sơ; thông tin quán; tài xế | Tìm địa chỉ trên bộ chọn mặc định | GET /api/v1/common/maps/search | q; latitude/longitude tạo điểm ưu tiên; tìm khi bấm nút; kết quả chọn tự điền tọa độ ẩn | Đã nối API | public/static/js/location-tools.js:85 |
| Đặt hàng; hồ sơ; thông tin quán; tài xế | Lấy tên địa chỉ từ GPS/ghim | GET /api/v1/common/maps/reverse | latitude; longitude; vẫn chọn ghim được nếu dịch vụ tìm tên bận | Đã nối API | public/static/js/location-tools.js:64 |
| Đặt hàng; hồ sơ; thông tin quán; tài xế | Tải ảnh món / ảnh quán / ảnh đại diện | POST /api/v1/common/upload | Multipart file + category; JPEG/PNG/WebP <=5 MiB; đợi upload xong trước Lưu | Đã nối API | public/static/js/location-tools.js:107 |
| Đặt hàng; hồ sơ; thông tin quán; tài xế | Hiện ảnh đã tải lên | GET /api/v1/common/uploads/{filename} | URL trả từ upload; xem trước và dùng khi lưu món/hồ sơ | Đã nối API | public/static/js/location-tools.js:110 |
| Đặt hàng; hồ sơ; thông tin quán; tài xế | Chọn kết quả địa chỉ / kéo ghim / dùng địa điểm | Không gọi API riêng | Lấy tọa độ từ bản đồ vào hidden input; không yêu cầu người dùng nhập số | Xử lý giao diện/điều hướng | public/static/js/location-tools.js:72 |

## API hỗ trợ

| Trang | Nút / thao tác | API | Dữ liệu và điều kiện | Mức nối | Mã nguồn |
|---|---|---|---|---|---|
| Chưa có nút riêng | API danh sách nhận xét có sẵn; giao diện hiện hiển thị điểm trung bình và gửi đánh giá, chưa có nút đọc danh sách nhận xét. | GET /api/v1/customer/restaurants/{restaurant_id}/reviews | Restaurant Reviews | Có API; chưa gắn nút riêng | docs/openapi.json |
| Chưa có nút riêng | API ảnh minh chứng có RBAC; tài xế đã gửi ảnh khi hoàn tất, chưa có nút tải ảnh riêng trong chi tiết đơn. | GET /api/v1/orders/{order_id}/delivery-proof | Download Proof | Có API; chưa gắn nút riêng | docs/openapi.json |
| Chưa có nút riêng | API lịch sử GPS có RBAC; tracking đã trả breadcrumbs, không có nút gọi riêng route này. | GET /api/v1/orders/{order_id}/route-history | Order Route History | Có API; chưa gắn nút riêng | docs/openapi.json |

## Điều hướng dùng chung

| Trang | Nút / thao tác | API | Dữ liệu và điều kiện | Mức nối | Mã nguồn |
|---|---|---|---|---|---|
| 20 trang HTML trong OpenAPI | Logo; menu phân hệ; trang chủ; giỏ; lịch sử; hồ sơ; trang nhận/chuyến/thu nhập; quản trị | Không gọi API riêng | Liên kết điều hướng. Trang đích tự gọi những API đã liệt kê; không cần thêm API cho mỗi link. | Xử lý giao diện/điều hướng | public/templates/components/; public/templates/layouts/ |
