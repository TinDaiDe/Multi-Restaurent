-- =============================================================================
-- Migration 007: Bảng quản lý phiên đăng xuất (Revoked Tokens) & Tệp tải lên (Uploaded Files)
-- Hỗ trợ nhóm API Xác thực & Dùng chung (STT 17–21) và Nhà hàng (STT 22–32)
-- =============================================================================

CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti VARCHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_type VARCHAR(16) NOT NULL DEFAULT 'ACCESS' CONSTRAINT revoked_token_type CHECK (token_type IN ('ACCESS', 'REFRESH')),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_revoked_tokens_user_id ON revoked_tokens(user_id);
CREATE INDEX IF NOT EXISTS idx_revoked_tokens_expires_at ON revoked_tokens(expires_at);

CREATE TABLE IF NOT EXISTS uploaded_files (
    id BIGSERIAL PRIMARY KEY,
    uploader_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category VARCHAR(32) NOT NULL DEFAULT 'general' CONSTRAINT upload_category_check CHECK (category IN ('dish', 'restaurant', 'document', 'avatar', 'general')),
    filename VARCHAR(120) NOT NULL UNIQUE,
    content_type VARCHAR(64) NOT NULL DEFAULT 'image/jpeg',
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
    public_url VARCHAR(500) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_uploaded_files_uploader ON uploaded_files(uploader_id);
