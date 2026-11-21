-- =============================================================================
-- Migration 004: Seed Dữ Liệu Kiểm Thử Toàn Diện Hệ Thống Multi-Restaurant
-- Bộ dữ liệu: 10 Khách hàng, 3 Nhà hàng, 5 Tài xế, 50 Món ăn thực tế
-- Mật khẩu chung cho tất cả tài khoản test: 12345678
-- Bcrypt Hash: $2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce
-- =============================================================================

-- =============================================================================
-- 1. SEED USERS: 3 CHỦ/QUẢN LÝ NHÀ HÀNG (RESTAURANT_MANAGER)
-- =============================================================================
INSERT INTO users (id, full_name, email, phone, password_hash, role, status, is_verified, avatar_url)
VALUES
    (11, 'Nguyễn Minh Trí (Quản lý Bếp Nhà)', 'bepnha.manager@labep.vn', '02838220011', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'RESTAURANT_MANAGER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1577219491135-ce391730fb2c?w=200'),
    (12, 'Lê Quốc Hùng (Chủ Phở Thăng Long)', 'phothanglong.manager@labep.vn', '02838330022', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'RESTAURANT_MANAGER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1583394293214-28ded15ee548?w=200'),
    (13, 'Trần Thanh Thảo (Chủ tiệm SayHi Food)', 'sayhifood.manager@labep.vn', '02838990033', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'RESTAURANT_MANAGER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=200')
ON CONFLICT (id) DO UPDATE 
SET full_name = EXCLUDED.full_name, email = EXCLUDED.email, phone = EXCLUDED.phone, role = EXCLUDED.role;

-- =============================================================================
-- 2. SEED USERS: 10 KHÁCH HÀNG (CUSTOMER)
-- =============================================================================
INSERT INTO users (id, full_name, email, phone, password_hash, role, status, is_verified, avatar_url)
VALUES
    (21, 'Nguyễn Văn An', 'customer01@labep.vn', '0901000001', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1535713875002-d1d0cf377fde?w=200'),
    (22, 'Lê Thị Bích Ngọc', 'customer02@labep.vn', '0901000002', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1494790108377-be9c29b29330?w=200'),
    (23, 'Trần Quang Khải', 'customer03@labep.vn', '0901000003', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1570295999919-56ceb5ecca61?w=200'),
    (24, 'Phạm Hoàng Minh', 'customer04@labep.vn', '0901000004', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?w=200'),
    (25, 'Đỗ Thùy Trang', 'customer05@labep.vn', '0901000005', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1438761681033-6461ffad8d80?w=200'),
    (26, 'Vũ Đức Cường', 'customer06@labep.vn', '0901000006', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1500648767791-00dcc994a43e?w=200'),
    (27, 'Mai Phương Thảo', 'customer07@labep.vn', '0901000007', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1544005313-94ddf0286df2?w=200'),
    (28, 'Bùi Hữu Phước', 'customer08@labep.vn', '0901000008', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1472099645785-5658abf4ff4e?w=200'),
    (29, 'Đinh Mỹ Duyên', 'customer09@labep.vn', '0901000009', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1517841905240-472988babdf9?w=200'),
    (30, 'Trịnh Công Tuấn', 'customer10@labep.vn', '0901000010', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1519085360753-af0119f7cbe7?w=200')
ON CONFLICT (id) DO UPDATE 
SET full_name = EXCLUDED.full_name, email = EXCLUDED.email, phone = EXCLUDED.phone, role = EXCLUDED.role;

-- =============================================================================
-- 3. SEED USERS: 5 TÀI XẾ (DRIVER)
-- =============================================================================
INSERT INTO users (id, full_name, email, phone, password_hash, role, status, is_verified, avatar_url)
VALUES
    (31, 'Trần Văn Bình', 'driver01@labep.vn', '0909000001', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1522075469751-3a6694fb2f61?w=200'),
    (32, 'Hoàng Văn Tuấn', 'driver02@labep.vn', '0909000002', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1506794778202-cad84cf45f1d?w=200'),
    (33, 'Lê Tấn Phát', 'driver03@labep.vn', '0909000003', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1628157582853-a796fa650a6a?w=200'),
    (34, 'Phạm Đình Trọng', 'driver04@labep.vn', '0909000004', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1539571696357-5a69c17a67c6?w=200'),
    (35, 'Đặng Quốc Bảo', 'driver05@labep.vn', '0909000005', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE, 'https://images.unsplash.com/photo-1517070208541-6ddc4d3efbcb?w=200')
ON CONFLICT (id) DO UPDATE 
SET full_name = EXCLUDED.full_name, email = EXCLUDED.email, phone = EXCLUDED.phone, role = EXCLUDED.role;

-- Đồng bộ sequence bảng users
SELECT setval('users_id_seq', (SELECT MAX(id) FROM users));

-- =============================================================================
-- 4. SEED 3 NHÀ HÀNG (RESTAURANTS)
-- =============================================================================
INSERT INTO restaurants (
    id, owner_id, name, slug, phone, address, latitude, longitude,
    max_delivery_radius_km, opening_time, closing_time, is_active, is_open,
    prep_time_minutes, rating_avg, rating_count, avatar_url, banner_url
)
VALUES
    (
        1, 11, 'Bếp Nhà — Cơm Niêu & Món Việt', 'bep-nha-com-nieu-mon-viet', '02838220011',
        '124 Nguyễn Thị Minh Khai, Phường Võ Thị Sáu, Quận 3, TP.HCM',
        10.7789210, 106.6914050, 7.5, '07:00:00', '21:30:00', TRUE, TRUE,
        15, 4.85, 230,
        'https://images.unsplash.com/photo-1555396273-367ea4eb4db5?w=500',
        'https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?w=1200'
    ),
    (
        2, 12, 'Phở & Bún Bò Cổ Truyền Thăng Long', 'pho-bun-bo-co-truyen-thang-long', '02838330022',
        '45 Cao Thắng, Phường 3, Quận 3, TP.HCM',
        10.7712340, 106.6834560, 8.0, '06:00:00', '22:00:00', TRUE, TRUE,
        12, 4.90, 310,
        'https://images.unsplash.com/photo-1582878826629-29b7ad1cdc43?w=500',
        'https://images.unsplash.com/photo-1544025162-d76694265947?w=1200'
    ),
    (
        3, 13, 'Tiệm Gà Rán Giòn & Trà Sữa SayHi', 'tiem-ga-ran-tra-sua-sayhi', '02838990033',
        '256 Nguyễn Thị Thập, Phường Tân Quy, Quận 7, TP.HCM',
        10.7423450, 106.7056780, 10.0, '08:30:00', '23:00:00', TRUE, TRUE,
        20, 4.78, 185,
        'https://images.unsplash.com/photo-1513639776629-7b61b0ac49cb?w=500',
        'https://images.unsplash.com/photo-1561758033-d89a9ad46330?w=1200'
    )
ON CONFLICT (id) DO UPDATE
SET owner_id = EXCLUDED.owner_id, name = EXCLUDED.name, address = EXCLUDED.address,
    latitude = EXCLUDED.latitude, longitude = EXCLUDED.longitude, rating_avg = EXCLUDED.rating_avg,
    phone = EXCLUDED.phone;

SELECT setval('restaurants_id_seq', (SELECT MAX(id) FROM restaurants));

-- =============================================================================
-- 5. SEED 5 HỒ SƠ TÀI XẾ (DRIVERS)
-- =============================================================================
INSERT INTO drivers (
    id, user_id, license_plate, vehicle_type, current_latitude, current_longitude,
    is_online, is_busy, rating_avg, rating_count, wallet_balance, last_active_at
)
VALUES
    (1, 31, '59-F1 839.21', 'MOTORBIKE', 10.7780000, 106.6930000, TRUE, FALSE, 4.92, 142, 650000.00, CURRENT_TIMESTAMP),
    (2, 32, '59-K2 456.78', 'MOTORBIKE', 10.7725000, 106.6850000, TRUE, FALSE, 4.88, 98, 480000.00, CURRENT_TIMESTAMP),
    (3, 33, '50-T1 688.99', 'ELECTRIC_SCOOTER', 10.7450000, 106.7080000, TRUE, FALSE, 4.95, 215, 720000.00, CURRENT_TIMESTAMP),
    (4, 34, '59-X3 234.56', 'MOTORBIKE', 10.7760000, 106.7000000, TRUE, TRUE, 4.80, 76, 350000.00, CURRENT_TIMESTAMP),
    (5, 35, '59-E1 777.88', 'MOTORBIKE', 10.7650000, 106.6800000, TRUE, FALSE, 5.00, 180, 890000.00, CURRENT_TIMESTAMP)
ON CONFLICT (id) DO UPDATE
SET user_id = EXCLUDED.user_id, license_plate = EXCLUDED.license_plate,
    current_latitude = EXCLUDED.current_latitude, current_longitude = EXCLUDED.current_longitude,
    is_online = EXCLUDED.is_online, is_busy = EXCLUDED.is_busy, wallet_balance = EXCLUDED.wallet_balance;

SELECT setval('drivers_id_seq', (SELECT MAX(id) FROM drivers));

-- =============================================================================
-- 6. SEED MENUS (DANH MỤC THỰC ĐƠN CHO 3 NHÀ HÀNG)
-- =============================================================================
INSERT INTO menus (id, restaurant_id, name, description, display_order, is_active)
VALUES
    -- Nhà hàng 1: Bếp Nhà (Menus 1 - 4)
    (1, 1, 'Cơm Niêu & Món Mặn', 'Các món cơm niêu cháy giòn ăn kèm món kho, rim đậm vị quê hương', 1, TRUE),
    (2, 1, 'Canh & Lẩu Dân Dã', 'Canh thanh nhiệt, chua cay giải ngấy chuẩn phong vị ba miền', 2, TRUE),
    (3, 1, 'Món Rau & Xào Đậm Đà', 'Rau củ quả tươi sạch chế biến xào tỏi, luộc chấm kho quẹt', 3, TRUE),
    (4, 1, 'Tráng Miệng & Trà Quê', 'Chè truyền thống thanh mát và các loại nước thảo mộc tốt cho sức khỏe', 4, TRUE),

    -- Nhà hàng 2: Phở & Bún Thăng Long (Menus 5 - 8)
    (5, 2, 'Phở Bò Bát Đá & Cổ Truyền', 'Nước dùng ninh xương bò 24 giờ thơm thảo mộc quế hồi', 1, TRUE),
    (6, 2, 'Bún Bò Huế & Đặc Sản', 'Bún sợi to chuẩn vị cố đô, chả cua Huế, sa tế ớt hiểm cay nồng', 2, TRUE),
    (7, 2, 'Món Ăn Kèm & Quẩy Nóng', 'Quẩy giòn giòn ăn phở, trứng trần béo ngậy, tiết hầm ngải cứu', 3, TRUE),
    (8, 2, 'Nước Uống Thanh Nhiệt', 'Nước mía sầu riêng tươi mát, trà quất mật ong sảng khoái', 4, TRUE),

    -- Nhà hàng 3: Gà Rán SayHi (Menus 9 - 12)
    (9, 3, 'Gà Rán Giòn Cay & Burger', 'Gà rán da giòn rụm sốt cay Hàn Quốc, Burger bò phô mai thơm lừng', 1, TRUE),
    (10, 3, 'Combo Nhóm & Gia Đình', 'Combo siêu tiết kiệm cho tiệc tùng, bạn bè và gia đình cuối tuần', 2, TRUE),
    (11, 3, 'Snack & Ăn Vặt Giòn Rụm', 'Khoai tây lắc phô mai, phô mai que béo ngậy kéo sợi', 3, TRUE),
    (12, 3, 'Trà Sữa & Trà Trái Cây SayHi', 'Trà sữa đậm vị Đài Loan, trà trái cây tươi mát lạnh đã khát', 4, TRUE)
ON CONFLICT (id) DO UPDATE
SET restaurant_id = EXCLUDED.restaurant_id, name = EXCLUDED.name, description = EXCLUDED.description, display_order = EXCLUDED.display_order;

SELECT setval('menus_id_seq', (SELECT MAX(id) FROM menus));

-- =============================================================================
-- 7. SEED 50 MÓN ĂN (FOOD_ITEMS) CHI TIẾT
-- =============================================================================
INSERT INTO food_items (
    id, restaurant_id, menu_id, name, description, base_price, discount_price,
    image_url, is_available, is_active, prep_time_minutes, options_schema
)
VALUES
    -- -------------------------------------------------------------------------
    -- Nhà hàng 1: Bếp Nhà (18 món)
    -- -------------------------------------------------------------------------
    -- Menu 1: Cơm Niêu & Món Mặn
    (
        1, 1, 1, 'Cơm niêu cháy giòn chấm kho quẹt tôm thịt',
        'Cơm niêu một mặt cháy vàng ươm giòn rụm, ăn cùng niêu kho quẹt tóp mỡ, tôm khô đậm đà khó cưỡng.',
        65000.00, 58000.00, 'https://images.unsplash.com/photo-1546069901-ba9599a7e63c?w=500',
        TRUE, TRUE, 15,
        '{"groups": [{"name": "Mức cháy của cơm", "required": true, "options": [{"title": "Cháy vừa (giòn nhẹ)", "price": 0}, {"title": "Cháy nhiều (giòn rụm)", "price": 0}]}, {"name": "Món thêm", "required": false, "options": [{"title": "Thêm tóp mỡ kho quẹt", "price": 15000}, {"title": "Đĩa rau luộc thập cẩm", "price": 20000}]}]}'::jsonb
    ),
    (
        2, 1, 1, 'Cá bống kho tộ nước màu dừa Bến Tre',
        'Cá bống tươi kho kẹo trong tộ đất với tiêu sọ Phú Quốc và nước màu dừa béo bùi thơm lừng.',
        75000.00, NULL, 'https://images.unsplash.com/photo-1534422298391-e4f8c172dddb?w=500',
        TRUE, TRUE, 20,
        '{"groups": [{"name": "Độ cay", "required": true, "options": [{"title": "Cay vừa", "price": 0}, {"title": "Cay nhiều tiêu ớt", "price": 0}, {"title": "Không cay (cho bé)", "price": 0}]}]}'::jsonb
    ),
    (
        3, 1, 1, 'Sườn non ram mặn ngọt óng ánh sốt tỏi',
        'Sườn non chặt khúc vừa ăn, ram xém cạnh ngấm đều sốt mắm tỏi ớt mật ong vàng óng.',
        85000.00, 79000.00, 'https://images.unsplash.com/photo-1544025162-d76694265947?w=500',
        TRUE, TRUE, 15, NULL
    ),
    (
        4, 1, 1, 'Gà ta kho gừng tươi lá chanh thơm nồng',
        'Gà ta thịt chắc ngọt kho săn cùng gừng non thái sợi và lá chanh bánh tẻ thanh mát.',
        79000.00, NULL, 'https://images.unsplash.com/photo-1604908176997-125f25cc6f3d?w=500',
        TRUE, TRUE, 15, NULL
    ),
    (
        5, 1, 1, 'Thịt ba chỉ luộc chấm mắm tôm cà pháo giòn',
        'Thịt ba chỉ luộc giòn bì thái mỏng, ăn kèm đĩa cà pháo giòn tan và chén mắm tôm chanh ớt sủi bọt.',
        69000.00, NULL, 'https://images.unsplash.com/photo-1504674900247-0877df9cc836?w=500',
        TRUE, TRUE, 10,
        '{"groups": [{"name": "Nước chấm kèm", "required": true, "options": [{"title": "Mắm tôm truyền thống", "price": 0}, {"title": "Nước mắm tỏi ớt chua ngọt", "price": 0}]}]}'::jsonb
    ),
    (
        6, 1, 1, 'Bò xào hành cần bông cải xanh ngọt mát',
        'Thịt bò thăn mềm xào lửa lớn cùng cần tây, hành tây và bông cải xanh tươi giữ trọn vị ngọt.',
        89000.00, 82000.00, 'https://images.unsplash.com/photo-1512058564366-18510be2db19?w=500',
        TRUE, TRUE, 12, NULL
    ),

    -- Menu 2: Canh & Lẩu Dân Dã
    (
        7, 1, 2, 'Canh chua cá lóc đồng bông điên điển',
        'Cá lóc đồng nấu cùng me chua, cà chua, thơm, dọc mùng và bông điên điển rực rỡ chuẩn vị miền Tây.',
        69000.00, 62000.00, 'https://images.unsplash.com/photo-1547592180-85f173990554?w=500',
        TRUE, TRUE, 15, NULL
    ),
    (
        8, 1, 2, 'Canh cua đồng mồng tơi mướp hương thanh mát',
        'Cua đồng giã tay nấu riêu dày đặc, ngọt thanh tự nhiên cùng mồng tơi non và mướp hương.',
        55000.00, NULL, 'https://images.unsplash.com/photo-1547592180-85f173990554?w=500',
        TRUE, TRUE, 15, NULL
    ),
    (
        9, 1, 2, 'Canh sườn hầm củ sen bắp ngọt bổ dưỡng',
        'Sườn heo non hầm mềm róc xương cùng củ sen giòn sần sật và bắp ngọt thanh lọc cơ thể.',
        65000.00, NULL, 'https://images.unsplash.com/photo-1604908177453-7462950a6a3b?w=500',
        TRUE, TRUE, 15, NULL
    ),
    (
        10, 1, 2, 'Canh nghêu thì là cà chua chua dịu',
        'Nghêu ngọt tự nhiên nấu cùng cà chua chín mọng và thì là thái nhỏ, nước canh trong chua thanh mát.',
        59000.00, 52000.00, 'https://images.unsplash.com/photo-1547592180-85f173990554?w=500',
        TRUE, TRUE, 12, NULL
    ),

    -- Menu 3: Món Rau & Xào Đậm Đà
    (
        11, 1, 3, 'Rau muống xào tỏi giòn xanh mướt',
        'Rau muống ngọn non xào to lửa với tỏi đập dập thơm lừng, giữ được màu xanh ngọc và độ giòn ngọt.',
        39000.00, 32000.00, 'https://images.unsplash.com/photo-1540420773420-3366772f4999?w=500',
        TRUE, TRUE, 10, NULL
    ),
    (
        12, 1, 3, 'Đậu bắp luộc chấm chao ớt Sa Đéc',
        'Đậu bắp xanh mướt luộc giòn ráo nước, chấm cùng chao môn béo ngậy dầm ớt cay the.',
        35000.00, NULL, 'https://images.unsplash.com/photo-1540420773420-3366772f4999?w=500',
        TRUE, TRUE, 8, NULL
    ),
    (
        13, 1, 3, 'Bông bí xào tôm nõn tươi giòn',
        'Bông bí tươi vàng ươm tước xơ kỹ lưỡng xào cùng tôm sú nõn bóc vỏ ngọt lịm.',
        65000.00, 59000.00, 'https://images.unsplash.com/photo-1540420773420-3366772f4999?w=500',
        TRUE, TRUE, 12, NULL
    ),
    (
        14, 1, 3, 'Cà tím nướng mỡ hành tóp mỡ sốt tỏi ớt',
        'Cà tím nướng than hoa thơm mùi khói đặc trưng, rưới mỡ hành xanh mướt, tóp mỡ giòn và nước mắm tỏi ớt.',
        45000.00, NULL, 'https://images.unsplash.com/photo-1540420773420-3366772f4999?w=500',
        TRUE, TRUE, 12, NULL
    ),

    -- Menu 4: Tráng Miệng & Trà Quê
    (
        15, 1, 4, 'Chè hạt sen long nhãn cùi dừa thanh nhã',
        'Hạt sen Huế bở bùi lồng trong cùi nhãn ngọt ngào, nấu với đường phèn thanh khiết.',
        35000.00, 29000.00, 'https://images.unsplash.com/photo-1551024709-8f23befc6f87?w=500',
        TRUE, TRUE, 5, NULL
    ),
    (
        16, 1, 4, 'Sương sáo hạt é cốt dừa hoa nhài',
        'Thạch sương sáo mềm mượt, hạt é nở đều bồng bềnh trong nước cốt dừa thơm ngát hương hoa nhài.',
        28000.00, NULL, 'https://images.unsplash.com/photo-1551024709-8f23befc6f87?w=500',
        TRUE, TRUE, 5, NULL
    ),
    (
        17, 1, 4, 'Nước mơ ngâm đường phèn đá mát lạnh',
        'Mơ rừng Bắc Hà ngâm đường phèn mật ong lâu năm, chua dịu giải nhiệt mùa hè cực tốt.',
        25000.00, 20000.00, 'https://images.unsplash.com/photo-1513558161293-cdaf765ed2fd?w=500',
        TRUE, TRUE, 5, NULL
    ),
    (
        18, 1, 4, 'Trà Atiso đỏ hạt chia thanh nhiệt',
        'Hoa atiso đỏ hibiscus ngâm ủ lạnh, kết hợp hạt chia organic và lát cam vàng thơm ngát.',
        30000.00, NULL, 'https://images.unsplash.com/photo-1513558161293-cdaf765ed2fd?w=500',
        TRUE, TRUE, 5, NULL
    ),

    -- -------------------------------------------------------------------------
    -- Nhà hàng 2: Phở & Bún Bò Thăng Long (16 món)
    -- -------------------------------------------------------------------------
    -- Menu 5: Phở Bò Bát Đá & Cổ Truyền
    (
        19, 2, 5, 'Phở bát đá đặc biệt bò Wagyu thượng hạng',
        'Nước dùng sôi sùng sục trong thau đá nóng 300 độ, tự tay nhúng bò Wagyu thái lát, nạm giòn và bánh phở.',
        129000.00, 115000.00, 'https://images.unsplash.com/photo-1582878826629-29b7ad1cdc43?w=500',
        TRUE, TRUE, 10,
        '{"groups": [{"name": "Loại bánh phở", "required": true, "options": [{"title": "Phở tươi bản nhỏ", "price": 0}, {"title": "Phở bản to Hà Nội", "price": 0}]}, {"name": "Hành ngò kèm", "required": false, "options": [{"title": "Nhiều hành hoa đầu hành", "price": 0}, {"title": "Không hành", "price": 0}]}]}'::jsonb
    ),
    (
        20, 2, 5, 'Phở bò tái nạm gầu giòn thơm lừng',
        'Sự kết hợp hoàn hảo giữa thịt thăn tái mềm ngọt, nạm chín đậm đà và gầu mỡ giòn sần sật béo ngậy.',
        65000.00, 58000.00, 'https://images.unsplash.com/photo-1582878826629-29b7ad1cdc43?w=500',
        TRUE, TRUE, 10, NULL
    ),
    (
        21, 2, 5, 'Phở bò sốt vang đỏ rượu vang thơm nức',
        'Bò nạm hầm nhừ cùng rượu vang chát đỏ, gấc tươi và thảo quả, màu nước cam đỏ óng ánh hấp dẫn.',
        75000.00, NULL, 'https://images.unsplash.com/photo-1582878826629-29b7ad1cdc43?w=500',
        TRUE, TRUE, 12, NULL
    ),
    (
        22, 2, 5, 'Phở bò tái lăn chảo nóng đậm vị Hà Thành',
        'Thịt bò đập dập xào nhanh tay trên lửa lớn cùng tỏi thơm và hành lá, trút ngập tô phở nóng hổi.',
        70000.00, 65000.00, 'https://images.unsplash.com/photo-1582878826629-29b7ad1cdc43?w=500',
        TRUE, TRUE, 10, NULL
    ),
    (
        23, 2, 5, 'Phở gà ta rút xương da vàng óng nước trong',
        'Gà mái dầu thả vườn luộc chuẩn độ giòn da róc thịt, nước dùng gà thanh ngọt thơm hương lá chanh.',
        60000.00, NULL, 'https://images.unsplash.com/photo-1582878826629-29b7ad1cdc43?w=500',
        TRUE, TRUE, 10, NULL
    ),
    (
        24, 2, 5, 'Phở cuốn bò xào rau thơm tươi mát (5 cuốn)',
        'Bánh phở tráng mỏng cuộn chặt tay với thịt bò xào lăn mềm, xà lách tươi và rau mùi, chấm mắm chua ngọt.',
        55000.00, 49000.00, 'https://images.unsplash.com/photo-1544025162-d76694265947?w=500',
        TRUE, TRUE, 8, NULL
    ),

    -- Menu 6: Bún Bò Huế & Đặc Sản
    (
        25, 2, 6, 'Bún bò Huế đặc biệt móng giò chả cua',
        'Tô bún đầy đặn ngập tràn nạm bò, móng giò hầm mềm, chả cua Huế vàng ruộm, huyết luộc và chả lụa.',
        75000.00, 68000.00, 'https://images.unsplash.com/photo-1594998893017-36147cbcae05?w=500',
        TRUE, TRUE, 10,
        '{"groups": [{"name": "Độ cay sa tế", "required": true, "options": [{"title": "Cay chuẩn vị Huế", "price": 0}, {"title": "Cay nhẹ", "price": 0}, {"title": "Không cay", "price": 0}]}, {"name": "Lựa chọn móng giò", "required": true, "options": [{"title": "Có móng giò", "price": 0}, {"title": "Đổi móng lấy thêm nạm bò", "price": 5000}]}]}'::jsonb
    ),
    (
        26, 2, 6, 'Bún bò tái bắp hoa chả cua thơm ngon',
        'Bắp hoa bò thái lát hoa văn đẹp mắt nhúng tái hồng hào, hòa quyện viên chả cua thơm béo.',
        65000.00, NULL, 'https://images.unsplash.com/photo-1594998893017-36147cbcae05?w=500',
        TRUE, TRUE, 10, NULL
    ),
    (
        27, 2, 6, 'Bún chả Hà Nội nướng than hoa thơm lừng',
        'Chả miếng và chả băm nướng cháy cạnh trên than hoa hồng, thả vào bát nước chấm đu đủ cà rốt ấm nóng.',
        65000.00, 59000.00, 'https://images.unsplash.com/photo-1544025162-d76694265947?w=500',
        TRUE, TRUE, 12,
        '{"groups": [{"name": "Lựa chọn chả", "required": true, "options": [{"title": "Nửa chả miếng nửa chả viên", "price": 0}, {"title": "Toàn bộ chả miếng", "price": 0}, {"title": "Toàn bộ chả băm viên", "price": 0}]}]}'::jsonb
    ),
    (
        28, 2, 6, 'Bún ốc nguội giấm bỗng sườn non',
        'Ốc mít béo giòn sần sật ngâm trong bát nước dùng giấm bỗng nếp chua dịu cay the, ăn kèm sườn non hầm.',
        60000.00, NULL, 'https://images.unsplash.com/photo-1594998893017-36147cbcae05?w=500',
        TRUE, TRUE, 10, NULL
    ),
    (
        29, 2, 6, 'Miến xào lươn giòn nấm hương mộc nhĩ',
        'Miến dong sợi dai giòn xào săn với lươn đồng chiên giòn rụm, nấm hương rừng và giá đỗ tươi.',
        75000.00, 69000.00, 'https://images.unsplash.com/photo-1512058564366-18510be2db19?w=500',
        TRUE, TRUE, 15, NULL
    ),

    -- Menu 7: Món Ăn Kèm & Quẩy Nóng
    (
        30, 2, 7, 'Quẩy giòn vàng ruộm Hà Nội (phần 3 cái)',
        'Quẩy bột mì chiên phồng xốp giòn rụm, nhúng nước dùng phở bò béo ngậy ăn cực bắt vị.',
        15000.00, 12000.00, 'https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=500',
        TRUE, TRUE, 2, NULL
    ),
    (
        31, 2, 7, 'Trứng gà ta trần nước phở béo ngậy (2 quả)',
        'Hai quả lòng đỏ trứng gà ta trần lòng đào trong muôi nước béo phở, rắc tiêu sọ và hành lá non.',
        20000.00, NULL, 'https://images.unsplash.com/photo-1525351484163-7529414344d8?w=500',
        TRUE, TRUE, 3, NULL
    ),
    (
        32, 2, 7, 'Tiết luộc hành trần nước lèo phở bò',
        'Bát tiết bò luộc mềm mịn như thạch, ngập tràn hành hoa và rau mùi thơm ngát chan nước phở đậm đà.',
        20000.00, NULL, 'https://images.unsplash.com/photo-1547592180-85f173990554?w=500',
        TRUE, TRUE, 3, NULL
    ),

    -- Menu 8: Nước Uống Thanh Nhiệt
    (
        33, 2, 8, 'Nước mía tươi sầu riêng ép đá lạnh',
        'Mía tươi ép nguyên chất hòa quyện cùng cơm sầu riêng Ri6 thơm béo ngậy ngọt lành.',
        25000.00, 20000.00, 'https://images.unsplash.com/photo-1513558161293-cdaf765ed2fd?w=500',
        TRUE, TRUE, 3, NULL
    ),
    (
        34, 2, 8, 'Trà quất mật ong hoa cúc sảng khoái',
        'Trà lài ủ lạnh lắc đều cùng nước cốt quất tươi, mật ong hoa rừng và hoa cúc vàng thanh nhiệt.',
        25000.00, NULL, 'https://images.unsplash.com/photo-1513558161293-cdaf765ed2fd?w=500',
        TRUE, TRUE, 3, NULL
    ),

    -- -------------------------------------------------------------------------
    -- Nhà hàng 3: Gà Rán & Trà Sữa SayHi (16 món)
    -- -------------------------------------------------------------------------
    -- Menu 9: Gà Rán Giòn Cay & Burger
    (
        35, 3, 9, 'Gà rán giòn rụm nguyên bản (2 miếng lớn)',
        'Đùi và má đùi gà tươi ướp 11 loại gia vị bí truyền, chiên ngập dầu vỏ ngoài giòn tan thịt mềm mọng nước.',
        69000.00, 59000.00, 'https://images.unsplash.com/photo-1562967914-608f82629710?w=500',
        TRUE, TRUE, 12,
        '{"groups": [{"name": "Phần gà chọn", "required": true, "options": [{"title": "1 Đùi + 1 Má đùi", "price": 0}, {"title": "2 Đùi tỏi", "price": 5000}, {"title": "2 Cánh gà", "price": 0}]}, {"name": "Sốt chấm kèm", "required": true, "options": [{"title": "Tương cà & tương ớt", "price": 0}, {"title": "Sốt mù tạt mật ong Honey Mustard", "price": 6000}]}]}'::jsonb
    ),
    (
        36, 3, 9, 'Gà rán sốt cay ngọt Hàn Quốc rắc mè rang (3 miếng)',
        'Gà giòn phủ lớp sốt Gochujang đỏ rực bóng bẩy cay ngọt mê đắm, rắc mè rang thơm lừng.',
        89000.00, 79000.00, 'https://images.unsplash.com/photo-1626082927389-6cd097cdc6ec?w=500',
        TRUE, TRUE, 15,
        '{"groups": [{"name": "Cấp độ cay", "required": true, "options": [{"title": "Cay vừa (dễ ăn)", "price": 0}, {"title": "Siêu cay xé lưỡi", "price": 0}]}]}'::jsonb
    ),
    (
        37, 3, 9, 'Gà rán sốt phô mai tuyết kem béo ngậy (3 miếng)',
        'Lớp bột phô mai tuyết trắng muốt phủ kín miếng gà nóng giòn, béo bùi ngọt dịu ăn là ghiền.',
        89000.00, 82000.00, 'https://images.unsplash.com/photo-1562967914-608f82629710?w=500',
        TRUE, TRUE, 15, NULL
    ),
    (
        38, 3, 9, 'Cánh gà chiên sốt bơ tỏi giòn tan (4 cánh)',
        'Cánh gà giữa chiên xóc đẫm sốt bơ Pháp và tỏi phi vàng rụm ngào ngạt hương thơm.',
        79000.00, NULL, 'https://images.unsplash.com/photo-1527477321005-4d01d719e700?w=500',
        TRUE, TRUE, 12, NULL
    ),
    (
        39, 3, 9, 'Burger gà giòn cay sốt Mayo kim chi',
        'Vỏ bánh nướng bơ kẹp miếng ức gà chiên giòn sốt cay Mayo béo nồng và kim chi giòn sần sật.',
        55000.00, 48000.00, 'https://images.unsplash.com/photo-1568901346375-23c9450c58cd?w=500',
        TRUE, TRUE, 10,
        '{"groups": [{"name": "Tùy chọn phô mai", "required": false, "options": [{"title": "Thêm lát phô mai Cheddar", "price": 10000}, {"title": "Gấp đôi thịt gà", "price": 25000}]}]}'::jsonb
    ),
    (
        40, 3, 9, 'Burger bò nướng phô mai kép sốt BBQ Mỹ',
        'Thịt bò xay nướng vỉ mọng nước kẹp cùng 2 lát phô mai chảy béo ngậy, hành tây xào caramen và sốt BBQ.',
        65000.00, 59000.00, 'https://images.unsplash.com/photo-1550547660-d9450f859349?w=500',
        TRUE, TRUE, 12, NULL
    ),

    -- Menu 10: Combo Nhóm & Gia Đình
    (
        41, 3, 10, 'Combo SayHi Tiệc Tùng Siêu To (Cho 4-5 người)',
        'Bao gồm: 5 miếng gà giòn sốt cay, 2 burger gà, 1 khoai lắc phô mai lớn, 4 lon Coca-Cola mát lạnh.',
        289000.00, 249000.00, 'https://images.unsplash.com/photo-1561758033-d89a9ad46330?w=500',
        TRUE, TRUE, 20, NULL
    ),
    (
        42, 3, 10, 'Combo Solo Đậm Vị (Cho 1 người)',
        'Bao gồm: 1 miếng gà giòn cay, 1 burger bò phô mai và 1 trà sữa trân châu đường đen size M.',
        119000.00, 99000.00, 'https://images.unsplash.com/photo-1561758033-d89a9ad46330?w=500',
        TRUE, TRUE, 12, NULL
    ),
    (
        43, 3, 10, 'Combo Cặp Đôi Hẹn Hò (Cho 2 người)',
        'Bao gồm: 2 gà rán sốt phô mai tuyết, 1 khoai tây múi cau lắc, 2 ly trà đào hồng đài.',
        159000.00, 139000.00, 'https://images.unsplash.com/photo-1561758033-d89a9ad46330?w=500',
        TRUE, TRUE, 15, NULL
    ),

    -- Menu 11: Snack & Ăn Vặt Giòn Rụm
    (
        44, 3, 11, 'Khoai tây lắc phô mai Cheddar giòn tan',
        'Khoai tây cọng Bỉ chiên vàng giòn rụm lắc đẫm bột phô mai mặn ngọt gây nghiện.',
        35000.00, 29000.00, 'https://images.unsplash.com/photo-1573080496219-bb080dd4f877?w=500',
        TRUE, TRUE, 8,
        '{"groups": [{"name": "Vị bột lắc", "required": true, "options": [{"title": "Vị Phô mai truyền thống", "price": 0}, {"title": "Vị Rong biển tỏi ớt", "price": 0}, {"title": "Vị Trứng muối béo bùi", "price": 5000}]}]}'::jsonb
    ),
    (
        45, 3, 11, 'Phô mai que Mozzarella kéo sợi vàng giòn (4 que)',
        'Phô mai Mozzarella nguyên khối áo bột chiên xù vàng ruộm, kéo sợi dài cả mét khi cắn.',
        39000.00, NULL, 'https://images.unsplash.com/photo-1531749668029-2db88e4276c7?w=500',
        TRUE, TRUE, 8, NULL
    ),
    (
        46, 3, 11, 'Bắp ngọt xào bơ tép ruốc mỡ hành thơm ngất',
        'Bắp Mỹ hạt vàng mọng sữa xào lửa nhỏ cùng bơ thực vật, tép ruốc mặn ngọt và mỡ hành xanh mướt.',
        30000.00, 25000.00, 'https://images.unsplash.com/photo-1551782450-a2132b4ba21d?w=500',
        TRUE, TRUE, 8, NULL
    ),

    -- Menu 12: Trà Sữa & Trà Trái Cây SayHi
    (
        47, 3, 12, 'Trà sữa trân châu đường đen SayHi Signature',
        'Cốt hồng trà Assam đậm vị kết hợp sữa tươi thanh trùng và trân châu đường đen dẻo quánh nấu mật.',
        42000.00, 35000.00, 'https://images.unsplash.com/photo-1558857563-b37cf05d8a58?w=500',
        TRUE, TRUE, 5,
        '{"groups": [{"name": "Kích cỡ ly", "required": true, "options": [{"title": "Size M (vừa)", "price": 0}, {"title": "Size L (lớn)", "price": 8000}]}, {"name": "Lượng đường", "required": true, "options": [{"title": "100% đường (bình thường)", "price": 0}, {"title": "70% đường", "price": 0}, {"title": "50% đường (ít ngọt)", "price": 0}, {"title": "30% đường", "price": 0}]}, {"name": "Lượng đá", "required": true, "options": [{"title": "100% đá", "price": 0}, {"title": "70% đá", "price": 0}, {"title": "50% đá", "price": 0}, {"title": "Không đá", "price": 0}]}, {"name": "Topping thêm", "required": false, "options": [{"title": "Thêm trân châu đen", "price": 6000}, {"title": "Thêm pudding trứng mềm", "price": 8000}, {"title": "Thêm kem cheese béo mặn", "price": 10000}]}]}'::jsonb
    ),
    (
        48, 3, 12, 'Trà sữa Oolong nướng thạch sương sáo Đài Loan',
        'Lá trà Oolong sấy than nướng thơm mùi khói nhẹ, hòa cùng sữa tươi thơm ngậy và thạch thảo mộc dai dai.',
        45000.00, 39000.00, 'https://images.unsplash.com/photo-1558857563-b37cf05d8a58?w=500',
        TRUE, TRUE, 5,
        '{"groups": [{"name": "Kích cỡ", "required": true, "options": [{"title": "Size M", "price": 0}, {"title": "Size L", "price": 8000}]}]}'::jsonb
    ),
    (
        49, 3, 12, 'Trà dâu tây ổi hồng hạt trân châu trắng 3Q',
        'Trà lài hoa thơm ngát ủ lạnh cùng mứt dâu tây Đà Lạt và sốt ổi hồng thanh khiết, trân châu giòn sần sật.',
        45000.00, 39000.00, 'https://images.unsplash.com/photo-1513558161293-cdaf765ed2fd?w=500',
        TRUE, TRUE, 5, NULL
    ),
    (
        50, 3, 12, 'Trà mãng cầu xiêm chua ngọt giải nhiệt ngày hè',
        'Mãng cầu tươi xé sợi dầm đường phèn, hòa cùng trà xanh lài thơm mát giải khát tức thì.',
        39000.00, 32000.00, 'https://images.unsplash.com/photo-1513558161293-cdaf765ed2fd?w=500',
        TRUE, TRUE, 5, NULL
    )
ON CONFLICT (id) DO UPDATE
SET restaurant_id = EXCLUDED.restaurant_id, menu_id = EXCLUDED.menu_id,
    name = EXCLUDED.name, description = EXCLUDED.description,
    base_price = EXCLUDED.base_price, discount_price = EXCLUDED.discount_price,
    image_url = EXCLUDED.image_url, is_available = EXCLUDED.is_available,
    options_schema = EXCLUDED.options_schema;

SELECT setval('food_items_id_seq', (SELECT MAX(id) FROM food_items));

-- =============================================================================
-- 8. TỰ ĐỘNG KHỞI TẠO VÍ TIỀN (WALLETS) CHO TẤT CẢ USER MỚI
-- =============================================================================
INSERT INTO wallets (user_id, owner_type, balance, locked_balance, min_required_balance, is_locked_for_dispatch)
SELECT 
    u.id,
    CASE 
        WHEN u.role = 'CUSTOMER' THEN 'CUSTOMER'::wallet_owner_enum
        WHEN u.role = 'DRIVER' THEN 'DRIVER'::wallet_owner_enum
        ELSE 'RESTAURANT'::wallet_owner_enum
    END,
    CASE 
        WHEN u.role = 'CUSTOMER' THEN 350000.00
        WHEN u.role = 'DRIVER' THEN 650000.00
        ELSE 5000000.00
    END,
    0.00,
    CASE WHEN u.role = 'DRIVER' THEN 100000.00 ELSE 0.00 END,
    FALSE
FROM users u
WHERE u.id >= 11
ON CONFLICT (user_id) DO UPDATE
SET balance = EXCLUDED.balance, min_required_balance = EXCLUDED.min_required_balance;

SELECT setval('wallets_id_seq', (SELECT MAX(id) FROM wallets));
