"""STT 15, STT 19, STT 20 & STT 45: Kiểm thử trực tiếp CSDL PostgreSQL + PostGIS & Spatial Index GiST.

Kiểm chứng thực tế trên container Docker `project_postgres_gis`:
1. Extension PostGIS đã kích hoạt và hoạt động.
2. Đủ 11 bảng thực thể lõi & giao dịch vận hành (Users, Restaurants, Drivers, Menus, FoodItems,
   Orders, OrderItems, Deliveries, Payments, Wallets, WalletTransactions).
3. Chỉ mục không gian GiST (`idx_restaurants_geom`, `idx_drivers_geom`, `idx_orders_delivery_geom`) đã active.
4. Truy vấn lọc bán kính 3km (`ST_DWithin`) và sắp xếp láng giềng gần nhất KNN (`<->`) chính xác, độ trễ < 300ms (NFR-07).
"""
import time
try:
    from sqlalchemy import inspect, text
except ImportError:
    inspect = None
    text = lambda s: s  # noqa: E731


def test_postgis_extension_and_all_11_tables_exist(db_engine):
    """Kiểm tra PostGIS 3.x và sự tồn tại của đầy đủ 11 bảng nghiệp vụ."""
    with db_engine.connect() as conn:
        postgis_ver = conn.execute(text("SELECT PostGIS_Version();")).scalar()
        assert postgis_ver is not None
        assert "3." in postgis_ver

    if hasattr(db_engine, "get_table_names"):
        tables = set(db_engine.get_table_names())
    else:
        inspector = inspect(db_engine)
        tables = set(inspector.get_table_names())
    expected = {
        "users",
        "restaurants",
        "drivers",
        "menus",
        "food_items",
        "orders",
        "order_items",
        "deliveries",
        "payments",
        "wallets",
        "wallet_transactions",
    }
    missing = expected - tables
    assert not missing, f"Thiếu các bảng trong CSDL: {missing}"


def test_gist_spatial_indexes_registered(db_engine):
    """STT 20: Xác nhận các chỉ mục không gian GiST đã được đăng ký trong pg_indexes."""
    sql = text(
        """
        SELECT indexname, indexdef
        FROM pg_indexes
        WHERE schemaname = 'public'
          AND indexname IN ('idx_restaurants_geom', 'idx_drivers_geom', 'idx_orders_delivery_geom');
        """
    )
    with db_engine.connect() as conn:
        rows = {r[0]: r[1].lower() for r in conn.execute(sql).fetchall()}

    assert "idx_restaurants_geom" in rows
    assert "using gist" in rows["idx_restaurants_geom"]
    assert "idx_drivers_geom" in rows
    assert "using gist" in rows["idx_drivers_geom"]
    assert "idx_orders_delivery_geom" in rows
    assert "using gist" in rows["idx_orders_delivery_geom"]


def test_dispatch_st_dwithin_3km_and_knn_latency_under_300ms(db_engine):
    """STT 26 & NFR-07: Tìm tài xế rảnh trong bán kính 3km bằng ST_DWithin + toán tử KNN <-> dưới 300ms."""
    dispatch_sql = text(
        """
        SELECT
            d.id AS driver_id,
            u.full_name,
            d.license_plate,
            ROUND(ST_Distance(r.geom::geography, d.geom::geography)::numeric, 2) AS distance_meters
        FROM restaurants r
        JOIN drivers d
          ON d.is_online = TRUE
         AND d.is_busy = FALSE
         AND ST_DWithin(r.geom::geography, d.geom::geography, 3000)
        JOIN users u ON u.id = d.user_id
        WHERE r.id = 1
        ORDER BY r.geom <-> d.geom
        LIMIT 5;
        """
    )
    t0 = time.perf_counter()
    with db_engine.connect() as conn:
        results = conn.execute(dispatch_sql).mappings().all()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert len(results) >= 1, "Phải tìm thấy ít nhất 1 tài xế trực tuyến trong bán kính 3km quanh Bếp Nhà"
    nearest = results[0]
    assert float(nearest["distance_meters"]) <= 3000.0
    assert float(nearest["distance_meters"]) < 200.0  # Seed driver cách quán ~68.02m
    assert elapsed_ms < 300.0, f"Độ trễ truy vấn không gian vượt ngưỡng NFR-07 (300ms): {elapsed_ms:.2f}ms"


def test_out_of_radius_point_excluded_by_st_dwithin(db_engine):
    """Đảm bảo tọa độ ngoài bán kính 3km (ví dụ Quận Thủ Đức cách Quận 3 > 10km) bị loại trừ chính xác."""
    far_query = text(
        """
        SELECT ST_DWithin(
            r.geom::geography,
            ST_SetSRID(ST_MakePoint(106.7718, 10.8506), 4326)::geography,
            3000
        )
        FROM restaurants r
        WHERE r.id = 1;
        """
    )
    with db_engine.connect() as conn:
        within_3km = conn.execute(far_query).scalar()
    assert within_3km is False
