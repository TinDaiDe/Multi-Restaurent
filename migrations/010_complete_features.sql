-- =============================================================================
-- Migration 010: Order Reviews, Auth Login Lockout & Operational Configs
-- (Strictly idempotent / re-runnable)
-- =============================================================================

-- 1. Order reviews submitted by customers after order completion
CREATE TABLE IF NOT EXISTS order_reviews (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL UNIQUE REFERENCES orders(id) ON DELETE CASCADE,
    customer_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id BIGINT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    driver_id BIGINT REFERENCES drivers(id) ON DELETE SET NULL,
    restaurant_rating SMALLINT NOT NULL CHECK (restaurant_rating BETWEEN 1 AND 5),
    driver_rating SMALLINT CHECK (driver_rating IS NULL OR driver_rating BETWEEN 1 AND 5),
    comment VARCHAR(500),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_order_reviews_restaurant_time
    ON order_reviews(restaurant_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_order_reviews_driver_time
    ON order_reviews(driver_id, created_at DESC);

-- 2. Brute-force login attempt lockout tracking (MAX_LOGIN_ATTEMPTS / LOGIN_LOCKOUT_MINUTES)
CREATE TABLE IF NOT EXISTS login_attempts (
    identifier VARCHAR(160) PRIMARY KEY,
    failed_count INTEGER NOT NULL DEFAULT 0 CHECK (failed_count >= 0),
    locked_until TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 3. Seed missing runtime configs matching Doc Sections 4.5.1 & 4.5.3
INSERT INTO system_configs (key, value, unit, description) VALUES
    ('RESTAURANT_ACCEPT_TIMEOUT_SEC', '300', 'giây', 'Thời gian chờ tối đa để nhà hàng xác nhận đơn trước khi tự hủy'),
    ('MAX_LOGIN_ATTEMPTS', '5', 'lần', 'Số lần nhập sai mật khẩu tối đa trước khi tạm khóa đăng nhập'),
    ('LOGIN_LOCKOUT_MINUTES', '15', 'phút', 'Thời gian tạm khóa đăng nhập sau khi vượt quá số lần sai')
ON CONFLICT (key) DO NOTHING;
