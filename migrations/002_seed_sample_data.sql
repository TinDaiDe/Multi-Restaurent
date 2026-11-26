-- =============================================================================
-- Migration 002: Seed dữ liệu mẫu (Khớp với UI 4 Actors trong Customer Templates)
-- =============================================================================

-- 1. Seed Users (4 Vai trò: ADMIN, RESTAURANT_MANAGER, DRIVER, CUSTOMER)
-- Mật khẩu mẫu: $2b$12$e80yq9gq7aFh0Y4k1g8bOuGq8b.p2Jb1... (Bcrypt hash cho '12345678')
INSERT INTO users (id, full_name, email, phone, password_hash, role, status, is_verified)
VALUES
    (1, 'Hệ thống Quản trị (Admin)', 'admin@labep.vn', '0900000001', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'ADMIN', 'ACTIVE', TRUE),
    (2, 'Chủ quán Bếp Nhà', 'partner@bepnha.vn', '02838229911', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'RESTAURANT_MANAGER', 'ACTIVE', TRUE),
    (3, 'Tài xế Trần Văn Bình', 'driver@labep.vn', '0909998888', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'DRIVER', 'ACTIVE', TRUE),
    (4, 'Khách hàng Nguyễn Văn A', 'khachhang@labep.vn', '0901234567', '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce', 'CUSTOMER', 'ACTIVE', TRUE)
ON CONFLICT (email) DO NOTHING;

-- Đồng bộ sequence bảng users
SELECT setval('users_id_seq', (SELECT MAX(id) FROM users));

-- 2. Seed Restaurant (Bếp Nhà — Cơm Ngon Mỗi Ngày)
INSERT INTO restaurants (
    id, owner_id, name, slug, phone, address, latitude, longitude,
    max_delivery_radius_km, opening_time, closing_time, is_active, is_open,
    prep_time_minutes, rating_avg, rating_count, avatar_url, banner_url
)
VALUES (
    1, 2, 'Bếp Nhà — Cơm Ngon Mỗi Ngày', 'bep-nha-com-ngon-moi-ngay', '02838229911',
    '124 Nguyễn Thị Minh Khai, Phường Võ Thị Sáu, Quận 3, TP.HCM',
    10.7789210, 106.6914050, 15.0, '07:00:00', '21:30:00', TRUE, TRUE,
    15, 4.90, 128,
    '/static/images/bep-nha-avatar.jpg', '/static/images/bep-nha-banner.jpg'
)
ON CONFLICT (id) DO NOTHING;

SELECT setval('restaurants_id_seq', (SELECT MAX(id) FROM restaurants));

-- 3. Seed Driver Profile (Tài xế liên kết với user_id=3)
INSERT INTO drivers (
    id, user_id, license_plate, vehicle_type, current_latitude, current_longitude,
    is_online, is_busy, rating_avg, rating_count, wallet_balance
)
VALUES (
    1, 3, '59F1-987.65', 'MOTORBIKE', 10.7791000, 106.6920000,
    TRUE, FALSE, 4.95, 84, 520000.00
)
ON CONFLICT (id) DO NOTHING;

SELECT setval('drivers_id_seq', (SELECT MAX(id) FROM drivers));

-- 4. Seed Menus (Danh mục của Bếp Nhà)
INSERT INTO menus (id, restaurant_id, name, description, display_order, is_active)
VALUES 
    (1, 1, 'Cơm & Món Mặn', 'Các món cơm dinh dưỡng trưa và tối chuẩn vị gia đình', 1, TRUE),
    (2, 1, 'Đồ uống & Tráng miệng', 'Thức uống thanh mát sảng khoái và món tráng miệng', 2, TRUE)
ON CONFLICT (id) DO NOTHING;

SELECT setval('menus_id_seq', (SELECT MAX(id) FROM menus));

-- 5. Seed Food Items
INSERT INTO food_items (
    id, restaurant_id, menu_id, name, description, base_price, discount_price,
    image_url, is_available, is_active, prep_time_minutes, options_schema
)
VALUES
    (
        1, 1, 1, 'Cơm gà nướng mật ong',
        'Gà nướng phủ sốt mật ong thơm dịu, dùng cùng cơm nóng và xà lách tươi.',
        59000.00, 52000.00, '/static/images/dishes/com-ga-nuong.jpg', TRUE, TRUE, 15,
        '{"groups": [{"name": "Khẩu phần", "required": true, "options": [{"title": "Vừa", "price": 0}, {"title": "Lớn", "price": 15000}]}, {"name": "Topping thêm", "required": false, "options": [{"title": "Trứng ốp la", "price": 10000}, {"title": "Canh rong biển", "price": 8000}]}]}'::jsonb
    ),
    (
        2, 1, 1, 'Cơm cá hồi áp chảo sốt chanh',
        'Cá hồi tươi phi lê áp chảo bơ tỏi ăn kèm sốt kem chanh và rau củ.',
        89000.00, NULL, '/static/images/dishes/com-ca-hoi.jpg', TRUE, TRUE, 20,
        '{"groups": [{"name": "Loại cơm", "required": true, "options": [{"title": "Cơm trắng", "price": 0}, {"title": "Gạo lứt dinh dưỡng", "price": 5000}]}]}'::jsonb
    ),
    (
        3, 1, 1, 'Cơm bò lúc lắc tiêu xanh',
        'Thịt bò thăn mềm xào chín tới cùng ớt chuông, hành tây và tiêu hạt Phú Quốc.',
        75000.00, NULL, '/static/images/dishes/com-bo-luc-lac.jpg', FALSE, TRUE, 15,
        NULL
    ),
    (
        4, 1, 2, 'Trà đào cam sả',
        'Trà lài ủ lạnh kết hợp đào ngâm giòn ngọt, nước cam tươi và hương sả nồng nàn.',
        35000.00, 30000.00, '/static/images/dishes/nuoc-sam-bi-dao.jpg', TRUE, TRUE, 5,
        '{"groups": [{"name": "Mức đá", "required": true, "options": [{"title": "100% đá", "price": 0}, {"title": "50% đá", "price": 0}, {"title": "Không đá", "price": 0}]}, {"name": "Mức đường", "required": true, "options": [{"title": "100% đường", "price": 0}, {"title": "70% đường", "price": 0}, {"title": "30% đường", "price": 0}]}]}'::jsonb
    )
ON CONFLICT (id) DO UPDATE SET image_url = COALESCE(NULLIF(food_items.image_url, ''), EXCLUDED.image_url);

SELECT setval('food_items_id_seq', (SELECT MAX(id) FROM food_items));

