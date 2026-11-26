-- Optional demo data; run only with --seed. No expiry; globally limited to 100 uses.
INSERT INTO customer_vouchers(code, discount_type, amount, min_subtotal, max_discount, usage_limit)
VALUES ('DEMO10', 'PERCENT', 10, 50000, 30000, 100)
ON CONFLICT (code) DO NOTHING;
