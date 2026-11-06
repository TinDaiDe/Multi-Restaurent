"""Migration Runner Script cho Hệ thống Multi-Restaurant.

Hỗ trợ chạy migration DDL và seed data cho PostgreSQL/PostGIS thông qua SQLAlchemy / raw connection.

Cách sử dụng:
    python migrations/run_migration.py --up       # Tạo bảng thực thể lõi
    python migrations/run_migration.py --seed     # Nạp dữ liệu mẫu
    python migrations/run_migration.py --down     # Rollback / Xóa bảng
    python migrations/run_migration.py --status   # Kiểm tra trạng thái các bảng
"""
import argparse
import os
from pathlib import Path
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from sqlalchemy import inspect, text

# Thêm root dự án vào sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.model.database import DATABASE_URL, get_engine


MIGRATION_DIR = Path(__file__).resolve().parent


def execute_sql_file(engine, file_path: Path):
    """Đọc và thực thi file SQL qua kết nối SQLAlchemy."""
    if not file_path.exists():
        print(f"[Error] Không tìm thấy file: {file_path}")
        return False

    print(f"[Migrate] Đang đọc file SQL: {file_path.name}...")
    sql_content = file_path.read_text(encoding="utf-8")

    # Tách câu lệnh theo khối DO $$ ... $$; hoặc từng statement
    with engine.begin() as conn:
        try:
            conn.execute(text(sql_content))
            print(f"[Success] Đã thực thi thành công: {file_path.name}")
            return True
        except Exception as exc:
            print(f"[Failure] Lỗi khi thực thi {file_path.name}: {exc}")
            return False


def run_up():
    print("=" * 60)
    print(" BẮT ĐẦU MIGRATION: KHỞI TẠO CÁC BẢNG THỰC THỂ LÕI")
    print(f" Target DB URL: {DATABASE_URL}")
    print("=" * 60)
    engine = get_engine()
    
    # Nếu đang chạy trên PostgreSQL, ưu tiên chạy file SQL chuẩn PostGIS
    if "postgresql" in engine.dialect.name.lower():
        ok1 = execute_sql_file(engine, MIGRATION_DIR / "001_initial_core_entities.sql")
        ok2 = execute_sql_file(engine, MIGRATION_DIR / "002_seed_sample_data.sql")
        ok3 = execute_sql_file(engine, MIGRATION_DIR / "003_transaction_and_wallet_entities.sql")
        return ok1 and ok2 and ok3
    else:
        # Nếu đang chạy trên SQLite fallback (chưa bật Docker/PostgreSQL)
        print("[Migrate] Phát hiện SQLite/fallback engine, khởi tạo bảng bằng SQLAlchemy Metadata...")
        from app.model import Base
        Base.metadata.create_all(bind=engine)
        print("[Success] Đã tạo thành công các bảng qua SQLAlchemy Metadata!")
        return True


def run_seed():
    print("=" * 60)
    print(" NẠP DỮ LIỆU MẪU (SEEDING SAMPLE DATA)")
    print("=" * 60)
    engine = get_engine()
    ok1 = execute_sql_file(engine, MIGRATION_DIR / "002_seed_sample_data.sql")
    ok2 = execute_sql_file(engine, MIGRATION_DIR / "003_transaction_and_wallet_entities.sql")
    return ok1 and ok2


def run_down():
    print("=" * 60)
    print(" ROLLBACK MIGRATION: XÓA CÁC BẢNG THỰC THỂ LÕI")
    print("=" * 60)
    engine = get_engine()
    if "postgresql" in engine.dialect.name.lower():
        sql_file = MIGRATION_DIR / "rollback_core_entities.sql"
        return execute_sql_file(engine, sql_file)
    else:
        print("[Rollback] Đang drop bảng bằng SQLAlchemy Metadata trên SQLite...")
        from app.model import Base
        Base.metadata.drop_all(bind=engine)
        print("[Success] Đã xóa toàn bộ các bảng lõi!")
        return True


def check_status():
    print("=" * 60)
    print(" KIỂM TRA TRẠNG THÁI CƠ SỞ DỮ LIỆU")
    print(f" Target DB URL: {DATABASE_URL}")
    print("=" * 60)
    try:
        engine = get_engine()
        inspector = inspect(engine)
        existing_tables = inspector.get_table_names()
        expected_tables = [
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
        ]

        print(f"Các bảng hiện có trong DB ({len(existing_tables)} bảng):")
        for t in existing_tables:
            print(f"  - {t}")

        print("\nKiểm tra toàn bộ 11 bảng thực thể lõi & giao dịch:")
        all_present = True
        for t in expected_tables:
            present = t in existing_tables
            status_icon = "✔ Tồn tại" if present else "✖ Chưa tạo"
            print(f"  [{status_icon}] {t}")
            if not present:
                all_present = False

        if all_present:
            print("\n>> Toàn bộ 11 bảng thực thể lõi & giao dịch vận hành đã sẵn sàng!")
        else:
            print("\n>> Cần chạy `python migrations/run_migration.py --up` để hoàn tất.")
    except Exception as exc:
        print(f"[Error] Không thể kết nối cơ sở dữ liệu: {exc}")


def main():
    parser = argparse.ArgumentParser(description="Multi-Restaurant Core Entities Migration")
    parser.add_argument("--up", action="store_true", help="Chạy migration tạo bảng")
    parser.add_argument("--seed", action="store_true", help="Chạy seed nạp dữ liệu mẫu")
    parser.add_argument("--down", action="store_true", help="Rollback xóa bảng")
    parser.add_argument("--status", action="store_true", help="Kiểm tra trạng thái bảng")

    args = parser.parse_args()

    if args.up:
        run_up()
    elif args.seed:
        run_seed()
    elif args.down:
        run_down()
    elif args.status:
        check_status()
    else:
        # Mặc định hiển thị status và hướng dẫn
        check_status()
        print("\nSử dụng các cờ lệnh sau:")
        print("  --up     : Tạo bảng lõi")
        print("  --seed   : Nạp dữ liệu mẫu")
        print("  --down   : Rollback xóa bảng")
        print("  --status : Kiểm tra trạng thái")


if __name__ == "__main__":
    main()
