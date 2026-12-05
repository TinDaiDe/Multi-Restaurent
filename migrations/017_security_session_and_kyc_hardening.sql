-- Migration 017: Session versioning, canonical phone normalization, OTP IP throttling, and KYC SHA-256 digests.

-- 1. Add session invalidation version & phone verification timestamp to users
ALTER TABLE users
    ADD COLUMN IF NOT EXISTS session_version INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS phone_verified_at TIMESTAMPTZ NULL;

-- 2. Normalize equivalent Vietnamese phone formats (+84 / 84 / spaces / hyphens -> leading 0)
UPDATE users
SET phone = CASE
    WHEN regexp_replace(phone, '[[:space:]().-]', '', 'g') LIKE '+84%'
        THEN '0' || substring(regexp_replace(phone, '[[:space:]().-]', '', 'g') FROM 4)
    WHEN regexp_replace(phone, '[[:space:]().-]', '', 'g') ~ '^84[0-9]{9}$'
        THEN '0' || substring(regexp_replace(phone, '[[:space:]().-]', '', 'g') FROM 3)
    ELSE regexp_replace(phone, '[[:space:]().-]', '', 'g')
END
WHERE phone IS DISTINCT FROM CASE
    WHEN regexp_replace(phone, '[[:space:]().-]', '', 'g') LIKE '+84%'
        THEN '0' || substring(regexp_replace(phone, '[[:space:]().-]', '', 'g') FROM 4)
    WHEN regexp_replace(phone, '[[:space:]().-]', '', 'g') ~ '^84[0-9]{9}$'
        THEN '0' || substring(regexp_replace(phone, '[[:space:]().-]', '', 'g') FROM 3)
    ELSE regexp_replace(phone, '[[:space:]().-]', '', 'g')
END;

-- 3. Harden otp_verifications: add ip_digest and allow CHANGE_PHONE purpose
ALTER TABLE otp_verifications
    ADD COLUMN IF NOT EXISTS ip_digest VARCHAR(64) NULL;

ALTER TABLE otp_verifications DROP CONSTRAINT IF EXISTS otp_verifications_purpose_check;
ALTER TABLE otp_verifications DROP CONSTRAINT IF EXISTS ck_otp_purpose;
ALTER TABLE otp_verifications
    ADD CONSTRAINT ck_otp_purpose CHECK (purpose IN ('REGISTER', 'RESET_PASSWORD', 'CHANGE_PHONE'));

CREATE INDEX IF NOT EXISTS idx_otp_ip_created
    ON otp_verifications(ip_digest, created_at DESC);

-- 4. Store SHA-256 content digest for uploaded KYC documents
ALTER TABLE verification_documents
    ADD COLUMN IF NOT EXISTS digest VARCHAR(64) NULL;
