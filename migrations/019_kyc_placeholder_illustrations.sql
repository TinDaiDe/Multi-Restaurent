-- Migration 019: Replace seeded food/banner photos in verification_documents with flat SVG KYC placeholders.

UPDATE verification_documents
SET file_path = CASE doc_type
        WHEN 'CCCD_FRONT' THEN '/static/images/kyc/cccd-front.svg'
        WHEN 'CCCD_BACK' THEN '/static/images/kyc/cccd-back.svg'
        WHEN 'DRIVER_LICENSE' THEN '/static/images/kyc/driver-license.svg'
        WHEN 'BUSINESS_LICENSE' THEN '/static/images/kyc/business-license.svg'
        WHEN 'FOOD_SAFETY_CERT' THEN '/static/images/kyc/food-safety-cert.svg'
        WHEN 'STORE_PHOTO' THEN '/static/images/kyc/store-photo.svg'
        ELSE '/static/images/kyc/cccd-front.svg'
    END,
    mime_type = 'image/svg+xml'
WHERE file_path LIKE '/static/images/%'
  AND file_path NOT LIKE '/static/images/kyc/%';
