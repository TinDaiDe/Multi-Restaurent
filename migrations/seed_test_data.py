"""Seeder Script - Tạo và nạp dữ liệu kiểm thử thực tế cho hệ thống Multi-Restaurant.

Bộ dữ liệu tiêu chuẩn:
- 10 Khách hàng (Customers) có ví tiền và địa chỉ thực tế tại TP.HCM
- 3 Nhà hàng (Restaurants) kèm 3 quản lý, tọa độ GPS và 12 danh mục thực đơn
- 5 Tài xế (Drivers) trực tuyến, có tọa độ GPS phân bố và số dư ví ký quỹ
- 50 Món ăn (Food Items) đầy đủ hình ảnh, mô tả, giá gốc/giảm và option_schema JSONB

Cách sử dụng:
    python migrations/seed_test_data.py              # Tự động kết nối và nạp dữ liệu
    python migrations/seed_test_data.py --init-tables # Tự tạo bảng nếu chưa có rồi nạp seed
    python migrations/seed_test_data.py --check       # Chỉ kiểm tra số lượng dữ liệu hiện có
"""

import argparse
import os
import re
import sys
from pathlib import Path
import urllib.parse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text, URL

# Xác định đường dẫn thư mục gốc của dự án
CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
ENV_FILE = PROJECT_ROOT / ".env"

# Load biến môi trường từ .env
if ENV_FILE.exists():
    load_dotenv(ENV_FILE)
else:
    load_dotenv()


def get_smart_engine():
    """Khởi tạo SQLAlchemy Engine thông minh, xử lý tốt mật khẩu có ký tự đặc biệt (@, #, !...)."""
    raw_db_url = os.getenv("DATABASE_URL", "")

    # Lấy các biến lẻ từ .env
    env_user = os.getenv("DB_USER", "postgres")
    env_pass = os.getenv("DB_PASSWORD", "")
    env_host = os.getenv("DB_HOST", "localhost")
    env_port = int(os.getenv("DB_PORT", 5432))
    env_name = os.getenv("DB_NAME", "restaurent_db")

    candidate_urls = []

    # 1. Thử tạo URL an toàn qua URL.create từ biến lẻ trong .env
    if env_pass:
        candidate_urls.append(
            URL.create(
                "postgresql+psycopg2",
                username=env_user,
                password=env_pass,
                host=env_host,
                port=env_port,
                database=env_name,
            )
        )
        # Thử thêm username 'postgres' nếu env_user khác
        if env_user != "postgres":
            candidate_urls.append(
                URL.create(
                    "postgresql+psycopg2",
                    username="postgres",
                    password=env_pass,
                    host=env_host,
                    port=env_port,
                    database=env_name,
                )
            )
        # Thử database alternative 'restaurant_db' nếu env_name có thể gõ khác chính tả
        alt_db = "restaurant_db" if env_name == "restaurent_db" else "restaurent_db"
        candidate_urls.append(
            URL.create(
                "postgresql+psycopg2",
                username="postgres",
                password=env_pass,
                host=env_host,
                port=env_port,
                database=alt_db,
            )
        )

    # 2. Xử lý chuỗi DATABASE_URL nếu có
    if raw_db_url:
        match = re.match(r"^postgresql(?:\+psycopg2)?://([^:]+):(.+)@([^:/]+)(?::(\d+))?/(.+)$", raw_db_url)
        if match:
            u, p, h, pt, d = match.groups()
            candidate_urls.append(
                URL.create(
                    "postgresql+psycopg2",
                    username=u,
                    password=p,
                    host=h,
                    port=int(pt) if pt else 5432,
                    database=d,
                )
            )

    # 3. Fallback mặc định Docker container
    candidate_urls.append(
        URL.create(
            "postgresql+psycopg2",
            username="dev_user",
            password="dev_password",
            host="localhost",
            port=5432,
            database="restaurent_db",
        )
    )

    last_error = None
    for url in candidate_urls:
        try:
            engine = create_engine(url, pool_pre_ping=True)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1;"))
                print(f"[Database] Kết nối thành công tới: {url.render_as_string(hide_password=True)}")
                return engine
        except Exception as exc:
            last_error = exc
            continue

    raise RuntimeError(f"Không thể kết nối tới cơ sở dữ liệu PostgreSQL. Chi tiết lỗi cuối: {last_error}")


def execute_sql_file(engine, file_path: Path):
    """Đọc và thực thi file SQL một cách an toàn."""
    if not file_path.exists():
        print(f"[Error] Không tìm thấy file: {file_path}")
        return False

    print(f"[SQL Runner] Đang thực thi {file_path.name}...")
    sql_text = file_path.read_text(encoding="utf-8")

    with engine.begin() as conn:
        conn.execute(text(sql_text))

    print(f"[SQL Runner] ✔ Hoàn tất: {file_path.name}")
    return True


def ensure_tables_exist(engine):
    """Kiểm tra và tự động khởi tạo các bảng và dữ liệu nền tảng nếu chưa có."""
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    required_tables = {"users", "restaurants", "drivers", "menus", "food_items", "wallets"}

    missing = required_tables - existing
    if missing:
        print(f"[Notice] Phát hiện thiếu các bảng: {', '.join(missing)}")
        print("[Notice] Tiến hành chạy migration tạo cấu trúc bảng (DDL)...")
        
        # 1. Tạo bảng thực thể lõi (001)
        m001 = CURRENT_DIR / "001_initial_core_entities.sql"
        if m001.exists() and "users" not in existing:
            execute_sql_file(engine, m001)
        
        # 2. Chạy 002 (Seed người dùng nền tảng cho 003 tham chiếu FK)
        m002 = CURRENT_DIR / "002_seed_sample_data.sql"
        if m002.exists():
            execute_sql_file(engine, m002)

        # 3. Tạo bảng giao dịch và ví (003)
        m003 = CURRENT_DIR / "003_transaction_and_wallet_entities.sql"
        if m003.exists() and "wallets" not in existing:
            execute_sql_file(engine, m003)


def print_summary(engine):
    """Truy vấn và in bảng thống kê trực quan số lượng dữ liệu đã nạp."""
    with engine.connect() as conn:
        total_customers = conn.execute(text("SELECT COUNT(*) FROM users WHERE role = 'CUSTOMER';")).scalar()
        total_managers = conn.execute(text("SELECT COUNT(*) FROM users WHERE role = 'RESTAURANT_MANAGER';")).scalar()
        total_drivers_users = conn.execute(text("SELECT COUNT(*) FROM users WHERE role = 'DRIVER';")).scalar()
        total_restaurants = conn.execute(text("SELECT COUNT(*) FROM restaurants;")).scalar()
        total_drivers = conn.execute(text("SELECT COUNT(*) FROM drivers;")).scalar()
        total_menus = conn.execute(text("SELECT COUNT(*) FROM menus;")).scalar()
        total_foods = conn.execute(text("SELECT COUNT(*) FROM food_items;")).scalar()
        total_wallets = conn.execute(text("SELECT COUNT(*) FROM wallets;")).scalar()

        print("\n" + "=" * 70)
        print("          BÁO CÁO KẾT QUẢ SEEDING DỮ LIỆU KIỂM THỬ THỰC TẾ")
        print("=" * 70)
        print(f"  ✔ Khách hàng (Customers)  : {total_customers:>3} / 10 yêu cầu  {'[ĐẠT]' if total_customers >= 10 else '[THIẾU]'}")
        print(f"  ✔ Nhà hàng (Restaurants)  : {total_restaurants:>3} /  3 yêu cầu  {'[ĐẠT]' if total_restaurants >= 3 else '[THIẾU]'}")
        print(f"  ✔ Quản lý nhà hàng        : {total_managers:>3} tài khoản")
        print(f"  ✔ Tài xế (Drivers)        : {total_drivers:>3} /  5 yêu cầu  {'[ĐẠT]' if total_drivers >= 5 else '[THIẾU]'}")
        print(f"  ✔ Danh mục thực đơn (Menus): {total_menus:>3} danh mục")
        print(f"  ✔ Món ăn (Food Items)     : {total_foods:>3} / 50 yêu cầu  {'[ĐẠT]' if total_foods >= 50 else '[THIẾU]'}")
        print(f"  ✔ Ví tiền (Wallets)       : {total_wallets:>3} ví tài khoản")
        print("-" * 70)

        # Lấy danh sách tài khoản mẫu để dev tiện test
        print("DANH SÁCH TÀI KHOẢN MẪU KIỂM THỬ (Mật khẩu chung: 12345678):")
        print("-" * 70)
        print(f"{'Vai trò':<20} | {'Họ tên':<25} | {'Email đăng nhập':<30}")
        print("-" * 70)

        sample_users = conn.execute(text("""
            SELECT role, full_name, email 
            FROM users 
            WHERE id IN (11, 12, 13, 21, 22, 23, 31, 32, 33)
            ORDER BY role DESC, id ASC;
        """)).fetchall()

        for u in sample_users:
            print(f"{u[0]:<20} | {u[1]:<25} | {u[2]:<30}")

        print("=" * 70 + "\n")


def run_seeder():
    """Hàm chạy toàn bộ quy trình Seeder dữ liệu mẫu."""
    print("=" * 70)
    print(" BẮT ĐẦU NẠP DỮ LIỆU MẪU KIỂM THỬ (MULTI-RESTAURANT SEEDER)")
    print("=" * 70)

    engine = get_smart_engine()

    # 1. Đảm bảo cấu trúc bảng đã sẵn sàng
    ensure_tables_exist(engine)

    # 2. Thực thi file seed 004
    seed_sql_file = CURRENT_DIR / "004_seed_test_data.sql"
    if not seed_sql_file.exists():
        print(f"[Error] Không tìm thấy file seed: {seed_sql_file}")
        sys.exit(1)

    ok = execute_sql_file(engine, seed_sql_file)
    if not ok:
        print("[Error] Nạp dữ liệu seed thất bại!")
        sys.exit(1)

    # 3. In kết quả tổng hợp
    print_summary(engine)


def main():
    parser = argparse.ArgumentParser(description="Multi-Restaurant Data Seeder CLI")
    parser.add_argument("--check", action="store_true", help="Chỉ kiểm tra số lượng dữ liệu hiện có")
    parser.add_argument("--init-tables", action="store_true", help="Chạy migration tạo bảng trước khi seed")
    args = parser.parse_args()

    engine = get_smart_engine()

    if args.check:
        print_summary(engine)
    elif args.init_tables:
        ensure_tables_exist(engine)
        run_seeder()
    else:
        run_seeder()


if __name__ == "__main__":
    main()
