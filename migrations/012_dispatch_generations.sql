-- Each admin redispatch begins a fresh invitation budget, retaining offer history.
ALTER TABLE orders ADD COLUMN IF NOT EXISTS dispatch_generation INTEGER NOT NULL DEFAULT 0;
ALTER TABLE driver_offers ADD COLUMN IF NOT EXISTS dispatch_generation INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_driver_offers_order_generation ON driver_offers(order_id, dispatch_generation);
CREATE INDEX IF NOT EXISTS idx_payment_intents_unused_expiry ON payment_intents(expires_at) WHERE used_order_id IS NULL;
