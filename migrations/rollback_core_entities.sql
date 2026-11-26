DROP TABLE IF EXISTS payment_intents CASCADE;
DROP TABLE IF EXISTS order_reviews CASCADE;
DROP TABLE IF EXISTS login_attempts CASCADE;
DROP TABLE IF EXISTS driver_location_logs CASCADE;
DROP TABLE IF EXISTS system_configs CASCADE;
DROP TABLE IF EXISTS uploaded_files CASCADE;
DROP TABLE IF EXISTS revoked_tokens CASCADE;
DROP TABLE IF EXISTS driver_offers CASCADE;
DROP TABLE IF EXISTS audit_logs CASCADE;
DROP TABLE IF EXISTS platform_fee_settings CASCADE;
-- =============================================================================
-- Migration Rollback: Xóa toàn bộ các bảng giao dịch & thực thể lõi
-- CẢNH BÁO: Script này sẽ xóa toàn bộ dữ liệu 23 bảng trong CSDL
-- =============================================================================

DROP TABLE IF EXISTS customer_cart_items CASCADE;
DROP TABLE IF EXISTS customer_vouchers CASCADE;

DROP TABLE IF EXISTS wallet_transactions CASCADE;
DROP TABLE IF EXISTS wallets CASCADE;
DROP TABLE IF EXISTS payments CASCADE;
DROP TABLE IF EXISTS deliveries CASCADE;
DROP TABLE IF EXISTS order_items CASCADE;
DROP TABLE IF EXISTS orders CASCADE;

DROP TABLE IF EXISTS food_items CASCADE;
DROP TABLE IF EXISTS menus CASCADE;
DROP TABLE IF EXISTS drivers CASCADE;
DROP TABLE IF EXISTS restaurants CASCADE;
DROP TABLE IF EXISTS users CASCADE;

DROP TYPE IF EXISTS wallet_tx_type_enum CASCADE;
DROP TYPE IF EXISTS wallet_owner_enum CASCADE;
DROP TYPE IF EXISTS delivery_status_enum CASCADE;
DROP TYPE IF EXISTS payment_status_enum CASCADE;
DROP TYPE IF EXISTS payment_method_enum CASCADE;
DROP TYPE IF EXISTS order_status_enum CASCADE;

DROP TYPE IF EXISTS vehicle_type_enum CASCADE;
DROP TYPE IF EXISTS user_status_enum CASCADE;
DROP TYPE IF EXISTS user_role_enum CASCADE;
DROP FUNCTION IF EXISTS update_updated_at_column CASCADE;
