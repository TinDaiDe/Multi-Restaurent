-- =============================================================================
-- Migration 003: Các bảng Giao dịch, Điều phối & Ví điện tử (STT 19 - Nguyễn Anh Hào)
-- Bảng: orders, order_items, deliveries, payments, wallets, wallet_transactions
-- Tương thích: PostgreSQL 15 + PostGIS 3.3
-- =============================================================================

-- 1. Khởi tạo các kiểu dữ liệu ENUM cho vòng đời đơn hàng, giao vận & thanh toán
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'order_status_enum') THEN
        CREATE TYPE order_status_enum AS ENUM (
            'PENDING_CONFIRMATION',
            'CONFIRMED',
            'PREPARING',
            'READY_FOR_PICKUP',
            'WAITING_FOR_DRIVER',
            'PICKED_UP',
            'DELIVERING',
            'COMPLETED',
            'CANCELLED',
            'REJECTED'
        );
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'payment_method_enum') THEN
        CREATE TYPE payment_method_enum AS ENUM ('COD', 'VNPAY', 'MOMO', 'WALLET');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'payment_status_enum') THEN
        CREATE TYPE payment_status_enum AS ENUM ('UNPAID', 'PAID', 'REFUNDED', 'FAILED');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'delivery_status_enum') THEN
        CREATE TYPE delivery_status_enum AS ENUM (
            'BROADCASTING',
            'ASSIGNED',
            'PICKED_UP',
            'OUT_FOR_DELIVERY',
            'DELIVERED',
            'FAILED'
        );
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'wallet_owner_enum') THEN
        CREATE TYPE wallet_owner_enum AS ENUM ('DRIVER', 'RESTAURANT', 'CUSTOMER');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'wallet_tx_type_enum') THEN
        CREATE TYPE wallet_tx_type_enum AS ENUM (
            'TOPUP',
            'WITHDRAW',
            'COD_DEDUCTION',
            'DELIVERY_EARNING',
            'RESTAURANT_PAYOUT',
            'REFUND'
        );
    END IF;
END $$;

-- -----------------------------------------------------------------------------
-- 2. Bảng ORDERS (Đơn đặt hàng & Máy trạng thái Order Lifecycle State Machine)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS orders (
    id BIGSERIAL PRIMARY KEY,
    order_code VARCHAR(32) NOT NULL UNIQUE,
    customer_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    restaurant_id BIGINT NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
    driver_id BIGINT REFERENCES drivers(id) ON DELETE SET NULL,
    status order_status_enum NOT NULL DEFAULT 'PENDING_CONFIRMATION',
    payment_method payment_method_enum NOT NULL DEFAULT 'COD',
    payment_status payment_status_enum NOT NULL DEFAULT 'UNPAID',
    subtotal_amount NUMERIC(12, 2) NOT NULL CHECK (subtotal_amount >= 0),
    delivery_fee NUMERIC(12, 2) NOT NULL DEFAULT 15000.00 CHECK (delivery_fee >= 0),
    discount_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (discount_amount >= 0),
    total_amount NUMERIC(12, 2) NOT NULL CHECK (total_amount >= 0),
    restaurant_commission_rate NUMERIC(5, 4) NOT NULL DEFAULT 0.1500,
    driver_commission_rate NUMERIC(5, 4) NOT NULL DEFAULT 0.1000,
    delivery_address VARCHAR(350) NOT NULL,
    delivery_latitude NUMERIC(10, 7) NOT NULL,
    delivery_longitude NUMERIC(10, 7) NOT NULL,
    customer_note TEXT,
    reject_or_cancel_reason VARCHAR(255),
    confirmed_at TIMESTAMP WITH TIME ZONE,
    prepared_at TIMESTAMP WITH TIME ZONE,
    delivered_at TIMESTAMP WITH TIME ZONE,
    cancelled_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Tọa độ giao hàng PostGIS để tính cự ly giao hàng thực tế
    delivery_geom geometry(Point, 4326) GENERATED ALWAYS AS (
        ST_SetSRID(ST_MakePoint(delivery_longitude, delivery_latitude), 4326)
    ) STORED
);

CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_restaurant_status ON orders(restaurant_id, status);
CREATE INDEX IF NOT EXISTS idx_orders_driver_status ON orders(driver_id, status);
CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_orders_delivery_geom ON orders USING GIST (delivery_geom);

-- -----------------------------------------------------------------------------
-- 3. Bảng ORDER_ITEMS (Chi tiết món ăn và nhóm tùy biến lúc đặt đơn)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS order_items (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    food_item_id BIGINT NOT NULL REFERENCES food_items(id) ON DELETE RESTRICT,
    item_name_snapshot VARCHAR(200) NOT NULL,
    unit_price NUMERIC(12, 2) NOT NULL CHECK (unit_price >= 0),
    options_selected JSONB,
    options_surcharge NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (options_surcharge >= 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    line_total NUMERIC(12, 2) NOT NULL CHECK (line_total >= 0),
    item_note VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items(order_id);

-- -----------------------------------------------------------------------------
-- 4. Bảng DELIVERIES (Phiên điều phối chuyến xe & Đối soát thu hộ COD)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS deliveries (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL UNIQUE REFERENCES orders(id) ON DELETE CASCADE,
    driver_id BIGINT REFERENCES drivers(id) ON DELETE SET NULL,
    status delivery_status_enum NOT NULL DEFAULT 'BROADCASTING',
    distance_km NUMERIC(6, 2) NOT NULL DEFAULT 1.50 CHECK (distance_km >= 0),
    shipping_fee NUMERIC(12, 2) NOT NULL CHECK (shipping_fee >= 0),
    driver_net_earning NUMERIC(12, 2) NOT NULL CHECK (driver_net_earning >= 0),
    cod_collected_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (cod_collected_amount >= 0),
    proof_image_url VARCHAR(500),
    assigned_at TIMESTAMP WITH TIME ZONE,
    picked_up_at TIMESTAMP WITH TIME ZONE,
    delivered_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_deliveries_driver_status ON deliveries(driver_id, status);

-- -----------------------------------------------------------------------------
-- 5. Bảng PAYMENTS (Giao dịch thanh toán điện tử Tokenized & COD)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payments (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    payer_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    transaction_ref VARCHAR(80) NOT NULL UNIQUE,
    method payment_method_enum NOT NULL,
    status payment_status_enum NOT NULL DEFAULT 'UNPAID',
    amount NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
    gateway_response_token VARCHAR(255),
    paid_at TIMESTAMP WITH TIME ZONE,
    refunded_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_payments_order_id ON payments(order_id);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status);

-- -----------------------------------------------------------------------------
-- 6. Bảng WALLETS (Ví đối tác Tài xế / Nhà hàng & Ngưỡng khóa nhận chuyến)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS wallets (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    owner_type wallet_owner_enum NOT NULL,
    balance NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    locked_balance NUMERIC(14, 2) NOT NULL DEFAULT 0.00 CHECK (locked_balance >= 0),
    min_required_balance NUMERIC(14, 2) NOT NULL DEFAULT 100000.00,
    is_locked_for_dispatch BOOLEAN NOT NULL DEFAULT FALSE,
    currency VARCHAR(10) NOT NULL DEFAULT 'VND',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_wallets_owner_type ON wallets(owner_type);

-- -----------------------------------------------------------------------------
-- 7. Bảng WALLET_TRANSACTIONS (Lịch sử biến động số dư ví & Khấu trừ COD)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS wallet_transactions (
    id BIGSERIAL PRIMARY KEY,
    wallet_id BIGINT NOT NULL REFERENCES wallets(id) ON DELETE CASCADE,
    order_id BIGINT REFERENCES orders(id) ON DELETE SET NULL,
    tx_type wallet_tx_type_enum NOT NULL,
    amount NUMERIC(14, 2) NOT NULL,
    balance_before NUMERIC(14, 2) NOT NULL,
    balance_after NUMERIC(14, 2) NOT NULL,
    description VARCHAR(300) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_wallet_tx_wallet_id ON wallet_transactions(wallet_id, created_at DESC);

-- -----------------------------------------------------------------------------
-- 8. Gắn Trigger tự động cập nhật `updated_at`
-- -----------------------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_orders_updated_at ON orders;
CREATE TRIGGER trg_orders_updated_at BEFORE UPDATE ON orders FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_deliveries_updated_at ON deliveries;
CREATE TRIGGER trg_deliveries_updated_at BEFORE UPDATE ON deliveries FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_payments_updated_at ON payments;
CREATE TRIGGER trg_payments_updated_at BEFORE UPDATE ON payments FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_wallets_updated_at ON wallets;
CREATE TRIGGER trg_wallets_updated_at BEFORE UPDATE ON wallets FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- =============================================================================
-- 9. SEED DỮ LIỆU GIAO DỊCH MẪU ĐỒNG BỘ VỚI GIAO DIỆN 4 PHÂN HỆ
-- =============================================================================
INSERT INTO wallets (id, user_id, owner_type, balance, locked_balance, min_required_balance, is_locked_for_dispatch)
VALUES
    (1, 2, 'RESTAURANT', 3850000.00, 0.00, 0.00, FALSE),
    (2, 3, 'DRIVER', 520000.00, 0.00, 100000.00, FALSE),
    (3, 4, 'CUSTOMER', 250000.00, 0.00, 0.00, FALSE)
ON CONFLICT (user_id) DO NOTHING;

SELECT setval('wallets_id_seq', COALESCE((SELECT MAX(id) FROM wallets), 1));

INSERT INTO orders (
    id, order_code, customer_id, restaurant_id, driver_id, status,
    payment_method, payment_status, subtotal_amount, delivery_fee, discount_amount, total_amount,
    delivery_address, delivery_latitude, delivery_longitude, customer_note, confirmed_at, prepared_at, delivered_at
)
VALUES
    (
        1, 'ORD-2026-085', 4, 1, 1, 'COMPLETED',
        'COD', 'PAID', 134000.00, 16000.00, 0.00, 150000.00,
        '19 Nguyễn Hữu Thọ, Phường Tân Phong, Quận 7, TP.HCM', 10.7326000, 106.6998000,
        'Giao tại sảnh tòa B', CURRENT_TIMESTAMP - INTERVAL '95 minutes',
        CURRENT_TIMESTAMP - INTERVAL '80 minutes', CURRENT_TIMESTAMP - INTERVAL '55 minutes'
    ),
    (
        2, 'ORD-2026-086', 4, 1, NULL, 'READY_FOR_PICKUP',
        'VNPAY', 'PAID', 119000.00, 15000.00, 0.00, 134000.00,
        '45 Lê Thánh Tôn, Phường Bến Nghé, Quận 1, TP.HCM', 10.7778000, 106.7012000,
        'Đóng gói kỹ nước sốt', CURRENT_TIMESTAMP - INTERVAL '25 minutes',
        CURRENT_TIMESTAMP - INTERVAL '5 minutes', NULL
    ),
    (
        3, 'ORD-2026-087', 4, 1, NULL, 'PREPARING',
        'VNPAY', 'PAID', 156000.00, 15000.00, 0.00, 171000.00,
        '210 Pasteur, Phường Võ Thị Sáu, Quận 3, TP.HCM', 10.7815000, 106.6902000,
        NULL, CURRENT_TIMESTAMP - INTERVAL '10 minutes', NULL, NULL
    ),
    (
        4, 'ORD-2026-089', 4, 1, NULL, 'PENDING_CONFIRMATION',
        'VNPAY', 'PAID', 184000.00, 19000.00, 0.00, 203000.00,
        '88 Đồng Khởi, Phường Bến Nghé, Quận 1, TP.HCM', 10.7760000, 106.7034000,
        'Ít hành, để riêng nước sốt', NULL, NULL, NULL
    ),
    (
        5, 'ORD-2026-090', 4, 1, NULL, 'PENDING_CONFIRMATION',
        'COD', 'UNPAID', 86000.00, 15000.00, 0.00, 101000.00,
        '12 Kỳ Đồng, Phường 9, Quận 3, TP.HCM', 10.7824000, 106.6832000,
        NULL, NULL, NULL, NULL
    )
ON CONFLICT (order_code) DO NOTHING;

SELECT setval('orders_id_seq', COALESCE((SELECT MAX(id) FROM orders), 1));

INSERT INTO order_items (id, order_id, food_item_id, item_name_snapshot, unit_price, options_selected, options_surcharge, quantity, line_total)
VALUES
    (1, 1, 1, 'Cơm gà nướng mật ong', 52000.00, '{"size": "Lớn", "topping": "Trứng ốp la"}'::jsonb, 25000.00, 1, 77000.00),
    (2, 1, 4, 'Trà đào cam sả', 30000.00, '{"ice": "70%", "sugar": "70%"}'::jsonb, 0.00, 1, 30000.00),
    (3, 2, 2, 'Cơm cá hồi áp chảo sốt chanh', 89000.00, '{"rice": "Cơm trắng"}'::jsonb, 0.00, 1, 89000.00),
    (4, 2, 4, 'Trà đào cam sả', 30000.00, '{"ice": "100%"}'::jsonb, 0.00, 1, 30000.00),
    (5, 3, 1, 'Cơm gà nướng mật ong', 52000.00, '{"size": "Vừa"}'::jsonb, 0.00, 3, 156000.00),
    (6, 4, 1, 'Cơm gà nướng mật ong', 52000.00, '{"size": "Lớn", "topping": "Trứng ốp la"}'::jsonb, 25000.00, 2, 154000.00),
    (7, 4, 4, 'Trà đào cam sả', 30000.00, '{"ice": "50%"}'::jsonb, 0.00, 1, 30000.00),
    (8, 5, 2, 'Cơm cá hồi áp chảo sốt chanh', 86000.00, NULL, 0.00, 1, 86000.00)
ON CONFLICT (id) DO NOTHING;

SELECT setval('order_items_id_seq', COALESCE((SELECT MAX(id) FROM order_items), 1));

INSERT INTO deliveries (id, order_id, driver_id, status, distance_km, shipping_fee, driver_net_earning, cod_collected_amount, assigned_at, picked_up_at, delivered_at)
VALUES
    (1, 1, 1, 'DELIVERED', 5.40, 16000.00, 14400.00, 150000.00, CURRENT_TIMESTAMP - INTERVAL '90 minutes', CURRENT_TIMESTAMP - INTERVAL '78 minutes', CURRENT_TIMESTAMP - INTERVAL '55 minutes'),
    (2, 2, NULL, 'BROADCASTING', 1.20, 15000.00, 13500.00, 0.00, NULL, NULL, NULL)
ON CONFLICT (order_id) DO NOTHING;

SELECT setval('deliveries_id_seq', COALESCE((SELECT MAX(id) FROM deliveries), 1));
-- Fresh demo: preparing orders are available for explicit driver acceptance.
-- Existing orphan assignments are repaired narrowly by migration 014.
INSERT INTO deliveries(order_id,driver_id,status,distance_km,shipping_fee,driver_net_earning)
SELECT o.id,NULL,'BROADCASTING',0.80,o.delivery_fee,
       ROUND(o.delivery_fee*(1-o.driver_commission_rate),2)
FROM orders o WHERE o.order_code='ORD-2026-087' AND o.driver_id IS NULL AND o.status='PREPARING'
ON CONFLICT(order_id) DO NOTHING;

INSERT INTO payments (id, order_id, payer_id, transaction_ref, method, status, amount, gateway_response_token, paid_at)
VALUES
    (1, 1, 4, 'TX-COD-2026-085', 'COD', 'PAID', 150000.00, NULL, CURRENT_TIMESTAMP - INTERVAL '55 minutes'),
    (2, 2, 4, 'TX-VNP-2026-086', 'VNPAY', 'PAID', 134000.00, 'tok_vnpay_99812ab7c', CURRENT_TIMESTAMP - INTERVAL '26 minutes'),
    (3, 3, 4, 'TX-VNP-2026-087', 'VNPAY', 'PAID', 171000.00, 'tok_vnpay_99812ac4e', CURRENT_TIMESTAMP - INTERVAL '11 minutes'),
    (4, 4, 4, 'TX-VNP-2026-089', 'VNPAY', 'PAID', 203000.00, 'tok_vnpay_99812af91', CURRENT_TIMESTAMP - INTERVAL '1 minute'),
    (5, 5, 4, 'TX-COD-2026-090', 'COD', 'UNPAID', 101000.00, NULL, NULL)
ON CONFLICT (transaction_ref) DO NOTHING;

SELECT setval('payments_id_seq', COALESCE((SELECT MAX(id) FROM payments), 1));

INSERT INTO wallet_transactions (id, wallet_id, order_id, tx_type, amount, balance_before, balance_after, description)
VALUES
    (1, 2, NULL, 'TOPUP', 655600.00, 0.00, 655600.00, 'Nạp ký quỹ đầu ca qua cổng VNPay'),
    (2, 2, 1, 'COD_DEDUCTION', -135600.00, 655600.00, 520000.00, 'Khấu trừ tiền thu hộ COD đơn #ORD-2026-085 (đã cấn trừ thù lao chuyến 14.400đ)'),
    (3, 1, 1, 'RESTAURANT_PAYOUT', 113900.00, 3736100.00, 3850000.00, 'Cộng doanh thu ròng đơn #ORD-2026-085 sau chiết khấu sàn 15%')
ON CONFLICT (id) DO NOTHING;

SELECT setval('wallet_transactions_id_seq', COALESCE((SELECT MAX(id) FROM wallet_transactions), 1));
