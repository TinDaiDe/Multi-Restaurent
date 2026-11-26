-- Additive, rerunnable upgrade for the frontend integration release.
ALTER TABLE orders ADD COLUMN IF NOT EXISTS recipient_name VARCHAR(150);
ALTER TABLE orders ADD COLUMN IF NOT EXISTS recipient_phone VARCHAR(20);
ALTER TABLE orders ADD COLUMN IF NOT EXISTS dispatch_radius_km NUMERIC(6,2);
ALTER TABLE orders ADD COLUMN IF NOT EXISTS driver_bonus NUMERIC(12,2) NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS payment_intents (
    token_hash VARCHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    method VARCHAR(16) NOT NULL,
    amount NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    expires_at TIMESTAMPTZ NOT NULL,
    used_order_id BIGINT REFERENCES orders(id) ON DELETE RESTRICT
);
