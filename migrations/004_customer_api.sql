-- Customer API persistence. Safe to run again; no changes to existing orders.
ALTER TABLE users ADD COLUMN IF NOT EXISTS delivery_addresses JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS voucher_code VARCHAR(50);

CREATE TABLE IF NOT EXISTS customer_cart_items (
    id BIGSERIAL PRIMARY KEY,
    customer_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dish_id BIGINT NOT NULL REFERENCES food_items(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL CONSTRAINT cart_quantity_range CHECK (quantity BETWEEN 1 AND 99),
    selected_toppings JSONB NOT NULL DEFAULT '[]'::jsonb,
    note VARCHAR(255) NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_customer_cart_items_customer ON customer_cart_items(customer_id);

CREATE TABLE IF NOT EXISTS customer_vouchers (
    code VARCHAR(50) PRIMARY KEY,
    discount_type VARCHAR(10) NOT NULL CONSTRAINT voucher_type CHECK (discount_type IN ('FIXED', 'PERCENT')),
    amount NUMERIC(12,2) NOT NULL CONSTRAINT voucher_amount CHECK (amount > 0 AND (discount_type != 'PERCENT' OR amount <= 100)),
    min_subtotal NUMERIC(12,2) NOT NULL DEFAULT 0,
    max_discount NUMERIC(12,2),
    starts_at TIMESTAMPTZ,
    expires_at TIMESTAMPTZ,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    usage_limit INTEGER,
    used_count INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT voucher_bounds CHECK (min_subtotal >= 0 AND (max_discount IS NULL OR max_discount >= 0)),
    CONSTRAINT voucher_usage CHECK (used_count >= 0 AND (usage_limit IS NULL OR usage_limit >= 0))
);
