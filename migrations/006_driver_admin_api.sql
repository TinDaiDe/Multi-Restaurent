-- Driver/admin API. Run after 001–004. Re-runnable; does not reset balances/data.
ALTER TABLE deliveries ADD COLUMN IF NOT EXISTS arrived_at_store_at TIMESTAMPTZ;
ALTER TABLE deliveries ADD COLUMN IF NOT EXISTS settled_at TIMESTAMPTZ;
ALTER TABLE deliveries ADD COLUMN IF NOT EXISTS cod_reserved_amount NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (cod_reserved_amount >= 0);

CREATE TABLE IF NOT EXISTS driver_offers (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    driver_id BIGINT NOT NULL REFERENCES drivers(id) ON DELETE CASCADE,
    status VARCHAR(12) NOT NULL DEFAULT 'OFFERED' CONSTRAINT driver_offer_status CHECK (status IN ('OFFERED','ACCEPTED','DECLINED','EXPIRED','CANCELLED')),
    expires_at TIMESTAMPTZ NOT NULL,
    responded_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_driver_offer_order_driver UNIQUE(order_id, driver_id)
);
CREATE INDEX IF NOT EXISTS idx_driver_offers_driver_status ON driver_offers(driver_id,status);
CREATE INDEX IF NOT EXISTS idx_driver_offers_order_id ON driver_offers(order_id);

CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGSERIAL PRIMARY KEY,
    actor_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    action VARCHAR(60) NOT NULL,
    entity_type VARCHAR(40) NOT NULL,
    entity_id VARCHAR(64) NOT NULL,
    before JSONB,
    after JSONB,
    reason VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_actor ON audit_logs(actor_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs(action);

CREATE TABLE IF NOT EXISTS platform_fee_settings (
    id INTEGER PRIMARY KEY CONSTRAINT singleton_fee_settings CHECK (id=1),
    version INTEGER NOT NULL DEFAULT 1,
    base_fee NUMERIC(12,2) NOT NULL DEFAULT 15000,
    base_distance_km NUMERIC(6,2) NOT NULL DEFAULT 2,
    per_km_fee NUMERIC(12,2) NOT NULL DEFAULT 5000,
    night_surcharge NUMERIC(12,2) NOT NULL DEFAULT 0,
    night_start_hour INTEGER NOT NULL DEFAULT 22,
    night_end_hour INTEGER NOT NULL DEFAULT 6,
    restaurant_commission_rate NUMERIC(5,4) NOT NULL DEFAULT 0.15,
    driver_commission_rate NUMERIC(5,4) NOT NULL DEFAULT 0.10,
    updated_by BIGINT REFERENCES users(id) ON DELETE RESTRICT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fee_nonnegative CHECK(base_fee>=0 AND base_distance_km>0 AND per_km_fee>=0 AND night_surcharge>=0),
    CONSTRAINT fee_commission_range CHECK(restaurant_commission_rate BETWEEN 0 AND 1 AND driver_commission_rate BETWEEN 0 AND 1),
    CONSTRAINT fee_night_hours CHECK(night_start_hour BETWEEN 0 AND 23 AND night_end_hour BETWEEN 0 AND 23 AND night_start_hour<>night_end_hour)
);
INSERT INTO platform_fee_settings(id) VALUES(1) ON CONFLICT(id) DO NOTHING;

-- One financial posting per order/wallet/type. Existing core seed obeys this.
CREATE UNIQUE INDEX IF NOT EXISTS uq_wallet_order_posting
ON wallet_transactions(wallet_id,order_id,tx_type)
WHERE order_id IS NOT NULL AND tx_type IN ('COD_DEDUCTION','DELIVERY_EARNING','RESTAURANT_PAYOUT','REFUND');
