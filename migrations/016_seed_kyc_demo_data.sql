-- Migration 016: Idempotent seed data for Admin, Pending/Rejected Partner KYC demo flows.
-- Default password for all seeded demo accounts: 12345678

DO $$
DECLARE
    admin_uid BIGINT;
    pending_driver_uid BIGINT;
    pending_rest_uid BIGINT;
    rejected_driver_uid BIGINT;
BEGIN
    SELECT id INTO admin_uid FROM users WHERE email = 'admin@labep.vn' OR phone = '0900000001' LIMIT 1;
    IF admin_uid IS NULL THEN
        INSERT INTO users (full_name, email, phone, password_hash, role, status, is_verified)
        VALUES (
            'Quản trị viên Hệ thống',
            'admin@labep.vn',
            '0900000001',
            '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce',
            'ADMIN',
            'ACTIVE',
            TRUE
        )
        RETURNING id INTO admin_uid;
    END IF;

    -- 1. Pending Driver sample (phone: 0981112221)
    SELECT id INTO pending_driver_uid FROM users WHERE phone = '0981112221' LIMIT 1;
    IF pending_driver_uid IS NULL THEN
        INSERT INTO users (full_name, email, phone, password_hash, role, status, is_verified)
        VALUES (
            'Tài xế Chờ Duyệt Minh Khang',
            'driver.pending@labep.vn',
            '0981112221',
            '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce',
            'DRIVER',
            'PENDING_APPROVAL',
            TRUE
        )
        RETURNING id INTO pending_driver_uid;

        INSERT INTO wallets (user_id, owner_type, balance, locked_balance, min_required_balance)
        VALUES (pending_driver_uid, 'DRIVER', 0, 0, 100000)
        ON CONFLICT (user_id) DO NOTHING;

        INSERT INTO drivers (user_id, license_plate, vehicle_type, is_online, is_busy)
        VALUES (pending_driver_uid, '59P2-345.67', 'MOTORBIKE', FALSE, FALSE)
        ON CONFLICT (user_id) DO NOTHING;

        INSERT INTO verification_documents (user_id, doc_type, file_path, mime_type, size_bytes, review_status)
        VALUES
            (pending_driver_uid, 'CCCD_FRONT', '/static/images/kyc/cccd-front.svg', 'image/svg+xml', 2200, 'PENDING'),
            (pending_driver_uid, 'CCCD_BACK', '/static/images/kyc/cccd-back.svg', 'image/svg+xml', 2100, 'PENDING'),
            (pending_driver_uid, 'DRIVER_LICENSE', '/static/images/kyc/driver-license.svg', 'image/svg+xml', 2300, 'PENDING');
    END IF;

    -- 2. Pending Restaurant sample (phone: 0981112222)
    SELECT id INTO pending_rest_uid FROM users WHERE phone = '0981112222' LIMIT 1;
    IF pending_rest_uid IS NULL THEN
        INSERT INTO users (full_name, email, phone, password_hash, role, status, is_verified)
        VALUES (
            'Chủ quán Phở Xưa Hoàng Nam',
            'merchant.pending@labep.vn',
            '0981112222',
            '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce',
            'RESTAURANT_MANAGER',
            'PENDING_APPROVAL',
            TRUE
        )
        RETURNING id INTO pending_rest_uid;

        INSERT INTO wallets (user_id, owner_type, balance, locked_balance, min_required_balance)
        VALUES (pending_rest_uid, 'RESTAURANT', 0, 0, 0)
        ON CONFLICT (user_id) DO NOTHING;

        INSERT INTO restaurants (
            owner_id, name, slug, phone, address, latitude, longitude,
            max_delivery_radius_km, opening_time, closing_time, is_active, is_open
        )
        VALUES (
            pending_rest_uid,
            'Phở Xưa — Gia Truyền Hà Nội',
            'pho-xua-gia-truyen-ha-noi',
            '0981112222',
            '88 Pasteur, Phường Bến Nghé, Quận 1, TP.HCM',
            10.7765000, 106.7012000, 15.0, '06:30:00', '21:30:00', FALSE, FALSE
        )
        ON CONFLICT (owner_id) DO NOTHING;

        INSERT INTO verification_documents (user_id, doc_type, file_path, mime_type, size_bytes, review_status)
        VALUES
            (pending_rest_uid, 'BUSINESS_LICENSE', '/static/images/kyc/business-license.svg', 'image/svg+xml', 2100, 'PENDING'),
            (pending_rest_uid, 'FOOD_SAFETY_CERT', '/static/images/kyc/food-safety-cert.svg', 'image/svg+xml', 2100, 'PENDING'),
            (pending_rest_uid, 'STORE_PHOTO', '/static/images/kyc/store-photo.svg', 'image/svg+xml', 2200, 'PENDING');
    END IF;

    -- 3. Rejected Driver sample (phone: 0981112223)
    SELECT id INTO rejected_driver_uid FROM users WHERE phone = '0981112223' LIMIT 1;
    IF rejected_driver_uid IS NULL THEN
        INSERT INTO users (full_name, email, phone, password_hash, role, status, is_verified, reject_reason)
        VALUES (
            'Tài xế Bị Từ Chối Tuấn Anh',
            'driver.rejected@labep.vn',
            '0981112223',
            '$2b$12$K8y4ZfH.W8h8yvTqW7.U4e8.9YqfK4.G1aJ8tB0u0hQeO/0K2J6Ce',
            'DRIVER',
            'REJECTED',
            TRUE,
            'Ảnh chụp GPLX bị mờ góc dưới, vui lòng chụp rõ nét và tải lên lại.'
        )
        RETURNING id INTO rejected_driver_uid;

        INSERT INTO wallets (user_id, owner_type, balance, locked_balance, min_required_balance)
        VALUES (rejected_driver_uid, 'DRIVER', 0, 0, 100000)
        ON CONFLICT (user_id) DO NOTHING;

        INSERT INTO drivers (user_id, license_plate, vehicle_type, is_online, is_busy)
        VALUES (rejected_driver_uid, '59D1-889.01', 'MOTORBIKE', FALSE, FALSE)
        ON CONFLICT (user_id) DO NOTHING;

        INSERT INTO verification_documents (user_id, doc_type, file_path, mime_type, size_bytes, review_status, reject_reason, reviewed_by, reviewed_at)
        VALUES
            (rejected_driver_uid, 'CCCD_FRONT', '/static/images/kyc/cccd-front.svg', 'image/svg+xml', 2200, 'APPROVED', NULL, admin_uid, CURRENT_TIMESTAMP),
            (rejected_driver_uid, 'DRIVER_LICENSE', '/static/images/kyc/driver-license.svg', 'image/svg+xml', 2300, 'REJECTED', 'Ảnh chụp GPLX bị mờ góc dưới, vui lòng chụp rõ nét và tải lên lại.', admin_uid, CURRENT_TIMESTAMP);
    END IF;
END $$;
