-- Migration 015: Auth OTP verifications, partner KYC documents, and extended account lifecycle.

-- 1. Extend user_status_enum with UNVERIFIED and REJECTED
ALTER TYPE user_status_enum ADD VALUE IF NOT EXISTS 'UNVERIFIED';
ALTER TYPE user_status_enum ADD VALUE IF NOT EXISTS 'REJECTED';

-- 2. Update users table: optional email, offline admin tracking, rejection reason
ALTER TABLE users
    ALTER COLUMN email DROP NOT NULL,
    ADD COLUMN IF NOT EXISTS created_by_admin_id BIGINT NULL REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS reject_reason TEXT NULL;

CREATE INDEX IF NOT EXISTS idx_users_created_by_admin ON users(created_by_admin_id);

-- 3. Create otp_verifications table
CREATE TABLE IF NOT EXISTS otp_verifications (
    otp_id        BIGSERIAL PRIMARY KEY,
    phone_number  VARCHAR(20) NOT NULL,
    otp_code      VARCHAR(6)  NOT NULL,
    purpose       VARCHAR(20) NOT NULL CHECK (purpose IN ('REGISTER', 'RESET_PASSWORD')),
    expires_at    TIMESTAMPTZ NOT NULL,
    is_used       BOOLEAN     NOT NULL DEFAULT FALSE,
    attempt_count INTEGER     NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_otp_phone_purpose
    ON otp_verifications(phone_number, purpose, is_used, expires_at DESC);

-- 4. Create verification_documents table
CREATE TABLE IF NOT EXISTS verification_documents (
    doc_id         BIGSERIAL PRIMARY KEY,
    user_id        BIGINT       NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    doc_type       VARCHAR(30)  NOT NULL CHECK (doc_type IN (
                       'CCCD_FRONT', 'CCCD_BACK', 'CCCD',
                       'DRIVER_LICENSE', 'VEHICLE_REG',
                       'BUSINESS_LICENSE', 'FOOD_SAFETY_CERT', 'STORE_PHOTO'
                   )),
    file_path      VARCHAR(500) NOT NULL,
    mime_type      VARCHAR(100) NOT NULL,
    size_bytes     INTEGER      NOT NULL CHECK (size_bytes > 0),
    review_status  VARCHAR(20)  NOT NULL DEFAULT 'PENDING' CHECK (review_status IN ('PENDING', 'APPROVED', 'REJECTED')),
    reject_reason  TEXT         NULL,
    reviewed_by    BIGINT       NULL REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at    TIMESTAMPTZ  NULL,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_verification_docs_user_status
    ON verification_documents(user_id, review_status);
