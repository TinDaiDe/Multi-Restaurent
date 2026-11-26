-- New restaurants start with a 15 km area; existing custom areas are preserved.
ALTER TABLE restaurants ALTER COLUMN max_delivery_radius_km SET DEFAULT 15.0;
-- One-time upgrade for only the untouched original demo area. The marker prevents
-- later reruns from overriding an explicit merchant change back to 7 km.
UPDATE restaurants r SET max_delivery_radius_km=15.0
WHERE r.slug='bep-nha-com-ngon-moi-ngay' AND r.max_delivery_radius_km=7.0
AND EXISTS (SELECT 1 FROM users u WHERE u.id=r.owner_id AND u.email='partner@bepnha.vn')
AND NOT EXISTS (SELECT 1 FROM system_configs WHERE key='DEMO_DELIVERY_RADIUS_V13_MIGRATED');
INSERT INTO system_configs(key,value,description)
VALUES ('DEMO_DELIVERY_RADIUS_V13_MIGRATED','1','Internal marker: preserve merchant delivery-area choices after maps upgrade')
ON CONFLICT (key) DO NOTHING;
