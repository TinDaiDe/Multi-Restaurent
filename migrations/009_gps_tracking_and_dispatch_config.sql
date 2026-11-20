-- =============================================================================
-- Migration 009: Driver GPS Telemetry History, PostGIS Geography GiST Indexes,
-- System Dispatch Configs & COD R_saved Preservation (Re-runnable)
-- =============================================================================

-- 1. Preserve R_saved (cod_reserved_amount) on deliveries by tracking release time separately
ALTER TABLE deliveries ADD COLUMN IF NOT EXISTS cod_reserve_released_at TIMESTAMPTZ;

UPDATE deliveries
SET cod_reserve_released_at = settled_at
WHERE settled_at IS NOT NULL
  AND cod_reserve_released_at IS NULL;

-- 2. Driver GPS breadcrumb history table (per-trip & per-driver tracking)
CREATE TABLE IF NOT EXISTS driver_location_logs (
    id BIGSERIAL PRIMARY KEY,
    driver_id BIGINT NOT NULL REFERENCES drivers(id) ON DELETE CASCADE,
    order_id BIGINT REFERENCES orders(id) ON DELETE SET NULL,
    latitude NUMERIC(10, 7) NOT NULL,
    longitude NUMERIC(10, 7) NOT NULL,
    heading NUMERIC(6, 2),
    speed_kmh NUMERIC(6, 2),
    accuracy_m NUMERIC(8, 2),
    is_anomaly BOOLEAN NOT NULL DEFAULT FALSE,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    geom geometry(Point, 4326) GENERATED ALWAYS AS (
        ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
    ) STORED
);

CREATE INDEX IF NOT EXISTS idx_driver_location_logs_driver_time
    ON driver_location_logs(driver_id, recorded_at DESC);

CREATE INDEX IF NOT EXISTS idx_driver_location_logs_order_time
    ON driver_location_logs(order_id, recorded_at ASC)
    WHERE order_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_driver_location_logs_geom
    ON driver_location_logs USING GIST (geom);

-- 3. PostGIS Geography GiST indexes for fast ST_DWithin queries (< 150ms SLA, NFR-02)
CREATE INDEX IF NOT EXISTS idx_restaurants_geog_gist
    ON restaurants USING GIST ((geom::geography));

CREATE INDEX IF NOT EXISTS idx_drivers_geog_gist
    ON drivers USING GIST ((geom::geography))
    WHERE geom IS NOT NULL;

-- 4. Runtime system configuration table matching Doc Section 4.5.1
CREATE TABLE IF NOT EXISTS system_configs (
    key VARCHAR(64) PRIMARY KEY,
    value VARCHAR(120) NOT NULL,
    unit VARCHAR(32),
    description VARCHAR(300),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO system_configs (key, value, unit, description) VALUES
    ('MAX_DISPATCH_RADIUS_KM', '3.0', 'km', 'Bán kính quét tài xế chuẩn bằng PostGIS ST_DWithin từ nhà hàng'),
    ('FALLBACK_DISPATCH_RADIUS_KM', '5.0', 'km', 'Bán kính mở rộng dự phòng khi vòng 3.0 km không có tài xế nhận'),
    ('DRIVER_OFFER_TIMEOUT_SEC', '30', 'giây', 'Thời gian đếm ngược để tài xế bấm chấp nhận cuốc xe'),
    ('MAX_DISPATCH_RETRY_COUNT', '3', 'lần', 'Số lần phát sóng điều phối tối đa sang tài xế kế tiếp'),
    ('DRIVER_GPS_INTERVAL_SEC', '10', 'giây', 'Chu kỳ ứng dụng tài xế gửi tọa độ GPS mới lên máy chủ'),
    ('GEOFENCE_ARRIVAL_RADIUS_M', '250', 'mét', 'Ngưỡng khoảng cách geofence cảnh báo tài xế gần điểm lấy/giao'),
    ('MAX_PLAUSIBLE_SPEED_KMH', '150', 'km/h', 'Ngưỡng tốc độ tối đa hợp lệ để gắn cờ nghi vấn nhảy tọa độ GPS')
ON CONFLICT (key) DO NOTHING;
