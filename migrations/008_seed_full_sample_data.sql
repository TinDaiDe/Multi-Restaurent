-- =============================================================================
-- Migration 008: Seeder dữ liệu mẫu đầy đủ phục vụ kiểm thử toàn hệ thống (STT 21)
-- Quy mô tối thiểu: 10 Khách hàng, 3 Nhà hàng, 5 Tài xế, 50 Món ăn
-- An toàn khi chạy lại nhiều lần (Idempotent - ON CONFLICT DO NOTHING).
-- =============================================================================

-- 1. Bổ sung 9 Khách hàng (cùng id=4 từ 002 => 10 Khách hàng), 2 Chủ quán (=> 3), 4 Tài xế (=> 5)
INSERT INTO users (id, full_name, email, phone, password_hash, role, status, is_verified)
VALUES
    -- 9 Khách hàng (id 5..13)
    (5,  'Nguyễn Minh Anh',   'customer2@labep.vn',  '0901000002', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE),
    (6,  'Trần Quốc Tuấn',    'customer3@labep.vn',  '0901000003', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE),
    (7,  'Phạm Thanh Hà',     'customer4@labep.vn',  '0901000004', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE),
    (8,  'Lê Hoàng Phúc',     'customer5@labep.vn',  '0901000005', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE),
    (9,  'Võ Thị Kim Ngân',   'customer6@labep.vn',  '0901000006', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE),
    (10, 'Đặng Gia Huy',      'customer7@labep.vn',  '0901000007', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE),
    (11, 'Bùi Ngọc Diệp',     'customer8@labep.vn',  '0901000008', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE),
    (12, 'Hoàng Đức Thịnh',   'customer9@labep.vn',  '0901000009', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE),
    (13, 'Ngô Thảo Vy',       'customer10@labep.vn', '0901000010', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE),
    -- 2 Chủ nhà hàng (id 14..15)
    (14, 'Chủ quán The Green Bowl', 'partner2@greenbowl.vn', '02838220002', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'RESTAURANT_MANAGER', 'ACTIVE', TRUE),
    (15, 'Chủ quán Bún Bò Cô Ba',   'partner3@bunbocoba.vn', '02838220003', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'RESTAURANT_MANAGER', 'ACTIVE', TRUE),
    -- 4 Tài xế (id 16..19)
    (16, 'Tài xế Lê Hoàng Nam',   'driver2@labep.vn', '0909000002', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE),
    (17, 'Tài xế Phạm Quốc Bảo',  'driver3@labep.vn', '0909000003', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE),
    (18, 'Tài xế Vũ Đình Khoa',   'driver4@labep.vn', '0909000004', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE),
    (19, 'Tài xế Nguyễn Hữu Tài', 'driver5@labep.vn', '0909000005', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE)
ON CONFLICT (id) DO NOTHING;

SELECT setval('users_id_seq', GREATEST((SELECT COALESCE(MAX(id), 1) FROM users), 19));

-- 2. Bổ sung 2 Nhà hàng (cùng id=1 => 3 Nhà hàng)
INSERT INTO restaurants (
    id, owner_id, name, slug, phone, address, latitude, longitude,
    max_delivery_radius_km, opening_time, closing_time, is_active, is_open,
    prep_time_minutes, rating_avg, rating_count, avatar_url, banner_url
)
VALUES
    (
        2, 14, 'The Green Bowl — Salad & Healthy Food', 'the-green-bowl-healthy', '02838220002',
        '45 Lê Lợi, Phường Bến Nghé, Quận 1, TP.HCM',
        10.7745120, 106.7008900, 7.0, '08:00:00', '22:00:00', TRUE, TRUE,
        12, 4.85, 96, '/static/images/green-bowl-avatar.jpg', '/static/images/green-bowl-banner.jpg'
    ),
    (
        3, 15, 'Bún Bò Cô Ba — Hương Vị Miền Trung', 'bun-bo-co-ba-mien-trung', '02838220003',
        '218 Phan Xích Long, Phường 2, Quận Phú Nhuận, TP.HCM',
        10.7991450, 106.6889200, 8.0, '06:30:00', '21:30:00', TRUE, TRUE,
        15, 4.80, 142, '/static/images/bun-bo-avatar.jpg', '/static/images/bun-bo-banner.jpg'
    )
ON CONFLICT (id) DO NOTHING;

SELECT setval('restaurants_id_seq', GREATEST((SELECT COALESCE(MAX(id), 1) FROM restaurants), 3));

-- 3. Bổ sung 4 Tài xế (cùng id=1 => 5 Tài xế)
INSERT INTO drivers (
    id, user_id, license_plate, vehicle_type, current_latitude, current_longitude,
    is_online, is_busy, rating_avg, rating_count, wallet_balance, last_active_at
)
VALUES
    (2, 16, '59G2-482.19', 'MOTORBIKE',        10.7760000, 106.6950000, TRUE,  FALSE, 4.92, 110, 650000.00, CURRENT_TIMESTAMP),
    (3, 17, '59C1-771.20', 'ELECTRIC_SCOOTER', 10.7810000, 106.6980000, TRUE,  FALSE, 4.88, 72,  480000.00, CURRENT_TIMESTAMP),
    (4, 18, '59D1-334.56', 'MOTORBIKE',        10.7950000, 106.6900000, TRUE,  FALSE, 4.80, 64,  390000.00, CURRENT_TIMESTAMP),
    (5, 19, '59H1-612.88', 'MOTORBIKE',        10.7350000, 106.7010000, FALSE, FALSE, 4.90, 53,  710000.00, CURRENT_TIMESTAMP)
ON CONFLICT (id) DO NOTHING;

SELECT setval('drivers_id_seq', GREATEST((SELECT COALESCE(MAX(id), 1) FROM drivers), 5));

-- 4. Đồng bộ Ví cho toàn bộ người dùng vừa thêm
INSERT INTO wallets (user_id, owner_type, balance, locked_balance, min_required_balance, is_locked_for_dispatch)
VALUES
    (5,  'CUSTOMER',   300000.00, 0.00, 0.00, FALSE),
    (6,  'CUSTOMER',   200000.00, 0.00, 0.00, FALSE),
    (7,  'CUSTOMER',   500000.00, 0.00, 0.00, FALSE),
    (8,  'CUSTOMER',   150000.00, 0.00, 0.00, FALSE),
    (9,  'CUSTOMER',   400000.00, 0.00, 0.00, FALSE),
    (10, 'CUSTOMER',   250000.00, 0.00, 0.00, FALSE),
    (11, 'CUSTOMER',   180000.00, 0.00, 0.00, FALSE),
    (12, 'CUSTOMER',   350000.00, 0.00, 0.00, FALSE),
    (13, 'CUSTOMER',   220000.00, 0.00, 0.00, FALSE),
    (14, 'RESTAURANT', 2450000.00, 0.00, 0.00, FALSE),
    (15, 'RESTAURANT', 1980000.00, 0.00, 0.00, FALSE),
    (16, 'DRIVER',     650000.00, 0.00, 100000.00, FALSE),
    (17, 'DRIVER',     480000.00, 0.00, 100000.00, FALSE),
    (18, 'DRIVER',     390000.00, 0.00, 100000.00, FALSE),
    (19, 'DRIVER',     710000.00, 0.00, 100000.00, FALSE)
ON CONFLICT (user_id) DO NOTHING;

SELECT setval('wallets_id_seq', COALESCE((SELECT MAX(id) FROM wallets), 1));

-- 5. Danh mục thực đơn mở rộng (Menus id 3..8)
INSERT INTO menus (id, restaurant_id, name, description, display_order, is_active)
VALUES
    (3, 1, 'Canh & Món Ăn Kèm', 'Canh chua, canh rong biển, đồ ăn thêm chuẩn cơm nhà', 3, TRUE),
    (4, 2, 'Salad & Poke Bowl', 'Rau củ hữu cơ tươi xanh kết hợp đạm lành mạnh', 1, TRUE),
    (5, 2, 'Sinh Tố & Nước Ép Detox', 'Nước ép lạnh nguyên chất 100% không đường tinh luyện', 2, TRUE),
    (6, 3, 'Bún Bò & Đặc Sản Huế', 'Nước dùng xương hầm sả ớt chuẩn vị cố đô', 1, TRUE),
    (7, 3, 'Bánh Huế & Món Khai Vị', 'Bánh bèo, bánh nậm, chả giò chiên giòn', 2, TRUE),
    (8, 3, 'Chè & Thức Uống', 'Chè bưởi, chè đậu ván và nước sâm mát lạnh', 3, TRUE)
ON CONFLICT (id) DO NOTHING;

SELECT setval('menus_id_seq', GREATEST((SELECT COALESCE(MAX(id), 1) FROM menus), 8));

-- 6. Bổ sung 46 Món ăn (id 5..50, cùng id 1..4 từ 002 => đủ 50 Món ăn)
INSERT INTO food_items (
    id, restaurant_id, menu_id, name, description, base_price, discount_price,
    image_url, is_available, is_active, prep_time_minutes, options_schema
)
VALUES
    -- Restaurant 1 (Bếp Nhà) - thêm 14 món (id 5..18) => 18 món
    (5,  1, 1, 'Cơm sườn nướng mật ong',           'Sườn cốt lết ướp mật ong nướng than hoa thơm lừng.',                   62000.00, 56000.00, '/static/images/dishes/com-suon-nuong.jpg', TRUE, TRUE, 15, '{"groups": [{"name": "Topping thêm", "required": false, "options": [{"title": "Trứng ốp la", "price": 10000}, {"title": "Chả trứng", "price": 12000}]}]}'::jsonb),
    (6,  1, 1, 'Cơm ba rọi kho tiêu tộ',           'Ba rọi kho nước màu dừa đậm đà ăn kèm cơm trắng.',                   58000.00, NULL,     '/static/images/dishes/com-ba-roi-kho-tieu.jpg', TRUE, TRUE, 15, NULL),
    (7,  1, 1, 'Cơm cá hú kho tộ',                 'Cá hú béo ngậy kho tiêu ớt chuẩn vị miền Nam.',                       65000.00, NULL,     '/static/images/dishes/com-ca-hu-kho-to.jpg', TRUE, TRUE, 18, NULL),
    (8,  1, 1, 'Cơm đùi gà chiên nước mắm',        'Đùi gà chiên giòn áo sốt mắm tỏi ớt.',                                 60000.00, 55000.00, '/static/images/dishes/com-dui-ga.jpg',     TRUE, TRUE, 15, NULL),
    (9,  1, 1, 'Cơm thịt kho trứng hột vịt',       'Thịt ba chỉ mềm rục kho cùng trứng vịt nước dừa.',                     59000.00, NULL,     '/static/images/dishes/thit-kho-trung.jpg', TRUE, TRUE, 15, NULL),
    (10, 1, 1, 'Cơm gà xé phay lá chanh',          'Gà ta xé phay trộn hành tây và lá chanh thơm dịu.',                   57000.00, NULL,     '/static/images/dishes/com-ga-xe-phay.jpg', TRUE, TRUE, 12, NULL),
    (11, 1, 1, 'Cơm mực xào sa tế',                'Mực ống tươi xào sa tế cay nhẹ cùng hành cần.',                        69000.00, NULL,     '/static/images/dishes/com-muc-xao-sa-te.jpg', TRUE, TRUE, 15, NULL),
    (12, 1, 1, 'Cơm bò xào bông thiên lý',         'Thịt bò thăn xào hoa thiên lý giòn ngọt.',                             72000.00, NULL,     '/static/images/dishes/com-bo-xao-thien-ly.jpg', TRUE, TRUE, 15, NULL),
    (13, 1, 3, 'Canh chua cá lóc',                 'Canh chua bông điên điển, bạc hà, cà chua thanh mát.',                 45000.00, NULL,     '/static/images/dishes/canh-chua-ca.jpg',   TRUE, TRUE, 10, NULL),
    (14, 1, 3, 'Canh khổ qua nhồi thịt',           'Khổ qua thanh nhiệt nhồi thịt băm nấm mèo.',                           40000.00, NULL,     '/static/images/dishes/canh-kho-qua.jpg',   TRUE, TRUE, 10, NULL),
    (15, 1, 3, 'Rau muống xào tỏi',                'Rau muống xanh giòn xào tỏi phi thơm.',                                28000.00, NULL,     '/static/images/dishes/rau-muong-xao.jpg',  TRUE, TRUE, 8,  NULL),
    (16, 1, 2, 'Trà chanh mật ong sả',             'Trà chanh tươi thanh nhiệt hòa quyện mật ong rừng.',                   32000.00, NULL,     '/static/images/dishes/tra-chanh-mat-ong.jpg', TRUE, TRUE, 5,  NULL),
    (17, 1, 2, 'Nước sâm bí đao hạt chia',         'Nấu thủ công từ bí đao, la hán quả và hạt chia.',                     25000.00, NULL,     '/static/images/dishes/nuoc-sam-bi-dao.jpg', TRUE, TRUE, 5,  NULL),
    (18, 1, 2, 'Sữa đậu nành lá dứa',              'Sữa đậu nành nguyên chất nấu cùng lá dứa tươi.',                       22000.00, NULL,     '/static/images/dishes/sua-dau-nanh-la-dua.jpg', TRUE, TRUE, 5,  NULL),

    -- Restaurant 2 (The Green Bowl) - 16 món (id 19..34)
    (19, 2, 4, 'Salad ức gà áp chảo mè rang',      'Ức gà mềm mọng cùng xà lách Romaine, cà chua bi và sốt mè rang.',     69000.00, 64000.00, '/static/images/dishes/salad-uc-ga.jpg',    TRUE, TRUE, 12, '{"groups": [{"name": "Loại sốt", "required": true, "options": [{"title": "Sốt mè rang", "price": 0}, {"title": "Sốt chanh leo", "price": 0}]}]}'::jsonb),
    (20, 2, 4, 'Poke Bowl cá hồi Na Uy',           'Cá hồi tươi cắt hạt lựu, bơ sáp, đậu nành Edamame và gạo lứt.',       109000.00, NULL,    '/static/images/dishes/poke-ca-hoi.jpg',    TRUE, TRUE, 12, NULL),
    (21, 2, 4, 'Bowl rau củ cầu vồng thuần chay',  'Đậu gà nướng, khoai lang mật, cải kale và sốt bơ chanh.',             65000.00, NULL,     '/static/images/dishes/bowl-gao-lut.jpg',   TRUE, TRUE, 10, NULL),
    (22, 2, 4, 'Salad bò nướng tiêu đen',          'Thăn bò nướng tái vừa ăn cùng rau rocket và sốt giấm balsamic.',      95000.00, NULL,     '/static/images/dishes/salad-bo-nuong.jpg', TRUE, TRUE, 15, NULL),
    (23, 2, 4, 'Bowl tôm sú nướng chanh dây',      'Tôm sú tươi áp chảo bơ tỏi, bắp ngọt, bơ và gạo lứt đỏ.',             92000.00, NULL,     '/static/images/dishes/bowl-tom-su.jpg',    TRUE, TRUE, 14, NULL),
    (24, 2, 4, 'Salad cá ngừ đại dương sốt chanh', 'Cá ngừ ngâm dầu ô-liu, trứng chần và rau củ trộn.',                   79000.00, NULL,     '/static/images/dishes/salad-ca-ngu.jpg',   TRUE, TRUE, 10, NULL),
    (25, 2, 4, 'Cơm gạo lứt ức gà sốt Teriyaki',   'Gạo lứt dẻo thơm cùng ức gà nướng sốt Teriyaki ít đường.',            75000.00, NULL,     '/static/images/dishes/com-gao-lut-teriyaki.jpg', TRUE, TRUE, 12, NULL),
    (26, 2, 4, 'Bánh mì nguyên cám kẹp bơ trứng',  'Bánh mì sourdough nguyên cám, bơ nghiền và trứng chần.',              58000.00, NULL,     '/static/images/dishes/banh-mi-bo-trung.jpg', TRUE, TRUE, 10, NULL),
    (27, 2, 4, 'Soup bí đỏ kem hạt điều',          'Bí đỏ Nhật hầm mịn béo ngậy cùng hạt điều rang.',                     52000.00, NULL,     '/static/images/dishes/soup-bi-do.jpg',     TRUE, TRUE, 10, NULL),
    (28, 2, 4, 'Wrap gà nướng rau củ nguyên cám',  'Bánh tortilla nguyên cám cuộn gà nướng và sốt sữa chua Hy Lạp.',       68000.00, NULL,     '/static/images/dishes/wrap-ga-nuong.jpg',  TRUE, TRUE, 10, NULL),
    (29, 2, 5, 'Nước ép cần tây táo xanh',         'Ép chậm 100% cần tây hữu cơ và táo xanh Granny Smith.',                48000.00, NULL,     '/static/images/dishes/nuoc-ep-xanh.jpg',   TRUE, TRUE, 5,  NULL),
    (30, 2, 5, 'Nước ép dứa cam cà rốt',           'Giàu vitamin C và beta-carotene tươi mát mỗi ngày.',                   45000.00, NULL,     '/static/images/dishes/nuoc-ep-dua-cam.jpg', TRUE, TRUE, 5,  NULL),
    (31, 2, 5, 'Sinh tố bơ chuối yến mạch',        'Bơ sáp Đắk Lắk xay mịn cùng chuối chín và sữa hạnh nhân.',             54000.00, NULL,     '/static/images/dishes/sinh-to-bo-chuoi.jpg', TRUE, TRUE, 6,  NULL),
    (32, 2, 5, 'Sinh tố việt quất sữa chua',      'Việt quất tươi xay cùng sữa chua Hy Lạp không đường.',                 59000.00, NULL,     '/static/images/dishes/sinh-to-viet-quat.jpg', TRUE, TRUE, 6,  NULL),
    (33, 2, 5, 'Trà Matcha yến mạch ít ngọt',      'Bột Matcha Uji Nhật Bản hòa quyện sữa yến mạch thanh nhẹ.',            52000.00, NULL,     '/static/images/dishes/tra-matcha-yen-mach.jpg', TRUE, TRUE, 5,  NULL),
    (34, 2, 5, 'Nước ép dưa hấu bạc hà',           'Dưa hấu đỏ ngọt mát kết hợp lá bạc hà tươi.',                         39000.00, NULL,     '/static/images/dishes/nuoc-ep-dua-hau.jpg', TRUE, TRUE, 5,  NULL),

    -- Restaurant 3 (Bún Bò Cô Ba) - 16 món (id 35..50)
    (35, 3, 6, 'Bún bò Huế đặc biệt',              'Đầy đủ nạm, gân, chả cua Huế, giò heo và huyết.',                    68000.00, 62000.00, '/static/images/dishes/bun-bo-hue.jpg',     TRUE, TRUE, 12, '{"groups": [{"name": "Kích cỡ", "required": true, "options": [{"title": "Tô thường", "price": 0}, {"title": "Tô đặc biệt", "price": 15000}]}]}'::jsonb),
    (36, 3, 6, 'Bún bò tái nạm gân',               'Thịt bò tái mềm, nạm bò thơm và gân giòn sần sật.',                   62000.00, NULL,     '/static/images/dishes/bun-bo-tai-nam.jpg', TRUE, TRUE, 12, NULL),
    (37, 3, 6, 'Bún bò giò heo chả cua',           'Giò heo hầm mềm cùng chả cua đồng nguyên chất.',                       65000.00, NULL,     '/static/images/dishes/bun-bo-gio-heo.jpg', TRUE, TRUE, 12, NULL),
    (38, 3, 6, 'Bún bò bắp hoa',                   'Bắp bò hoa thái mỏng ăn kèm nước dùng sả ớt đậm đà.',                  64000.00, NULL,     '/static/images/dishes/bun-bo-bap-hoa.jpg', TRUE, TRUE, 12, NULL),
    (39, 3, 6, 'Bún thịt nướng mắm nêm',           'Thịt heo nướng than thơm lừng chan mắm nêm Dì Cẩn.',                   55000.00, NULL,     '/static/images/dishes/bun-thit-nuong.jpg', TRUE, TRUE, 12, NULL),
    (40, 3, 6, 'Mì Quảng gà ta trứng cút',         'Mì Quảng sợi vàng ươm cùng gà ta kho nghệ và bánh tráng mè.',          59000.00, NULL,     '/static/images/dishes/mi-quang-ga.jpg',    TRUE, TRUE, 14, NULL),
    (41, 3, 6, 'Cơm hến Vỹ Dạ',                    'Hến xào xúc bánh đa, tóp mỡ, đậu phộng và mắm ruốc Huế.',              49000.00, NULL,     '/static/images/dishes/com-hen-hue.jpg',    TRUE, TRUE, 10, NULL),
    (42, 3, 6, 'Bún hến đặc sản Huế',              'Bún tươi ăn cùng hến xào cay nồng và rau sống thái nhỏ.',               49000.00, NULL,     '/static/images/dishes/bun-hen-hue.jpg',    TRUE, TRUE, 10, NULL),
    (43, 3, 7, 'Bánh bèo chén Huế (6 chén)',       'Bánh bèo bột lọc mịn phủ tôm chấy và da heo chiên giòn.',              42000.00, NULL,     '/static/images/dishes/banh-beo-hue.jpg',   TRUE, TRUE, 10, NULL),
    (44, 3, 7, 'Bánh bột lọc lá chuối (5 cái)',    'Bánh bột lọc nhân tôm thịt rim đậm đà gói lá chuối.',                  45000.00, NULL,     '/static/images/dishes/banh-bot-loc.jpg',   TRUE, TRUE, 10, NULL),
    (45, 3, 7, 'Bánh nậm Huế (5 cái)',             'Bánh nậm mềm tan nhân tôm thịt băm truyền thống.',                     45000.00, NULL,     '/static/images/dishes/banh-nam-hue.jpg',   TRUE, TRUE, 10, NULL),
    (46, 3, 7, 'Nem lụi Huế (4 cây)',              'Nem lụi nướng sả cuốn bánh tráng rau sống và nước lèo.',               56000.00, NULL,     '/static/images/dishes/nem-lui-hue.jpg',    TRUE, TRUE, 12, NULL),
    (47, 3, 7, 'Chả giò tôm thịt giòn rụm',        'Chả giò cuốn rế chiên vàng giòn nhân tôm thịt nấm mèo.',               48000.00, NULL,     '/static/images/dishes/cha-gio-tom-thit.jpg', TRUE, TRUE, 10, NULL),
    (48, 3, 8, 'Chè bưởi cố đô',                   'Cùi bưởi giòn sần sật nấu cùng đậu xanh và nước cốt dừa.',            30000.00, NULL,     '/static/images/dishes/che-buoi.jpg',       TRUE, TRUE, 5,  NULL),
    (49, 3, 8, 'Chè bột lọc heo quay',             'Đặc sản độc đáo của ẩm thực Huế ngọt thanh mặn nhẹ.',                  34000.00, NULL,     '/static/images/dishes/che-bot-loc-heo-quay.jpg', TRUE, TRUE, 5,  NULL),
    (50, 3, 8, 'Trà tắc xí muội',                  'Trà xanh tươi kết hợp tắc thơm và xí muội chua ngọt.',                 25000.00, NULL,     '/static/images/dishes/tra-tac-xi-muoi.jpg', TRUE, TRUE, 5,  NULL)
ON CONFLICT (id) DO UPDATE SET image_url = COALESCE(NULLIF(food_items.image_url, ''), EXCLUDED.image_url);

SELECT setval('food_items_id_seq', GREATEST((SELECT COALESCE(MAX(id), 1) FROM food_items), 50));
