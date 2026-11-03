-- =============================================================================
-- Migration Rollback: Xóa các bảng thực thể lõi
-- CẢNH BÁO: Script này sẽ xóa toàn bộ dữ liệu bảng users, restaurants, drivers, menus, food_items
-- =============================================================================

DROP TABLE IF EXISTS food_items CASCADE;
DROP TABLE IF EXISTS menus CASCADE;
DROP TABLE IF EXISTS drivers CASCADE;
DROP TABLE IF EXISTS restaurants CASCADE;
DROP TABLE IF EXISTS users CASCADE;

DROP TYPE IF EXISTS vehicle_type_enum CASCADE;
DROP TYPE IF EXISTS user_status_enum CASCADE;
DROP TYPE IF EXISTS user_role_enum CASCADE;
DROP FUNCTION IF EXISTS update_updated_at_column CASCADE;

