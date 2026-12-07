"""Migration Runner Script cho Hệ thống Multi-Restaurant.

Hỗ trợ chạy migration DDL và seed data cho PostgreSQL/PostGIS thông qua SQLAlchemy / raw connection.

Cách sử dụng:
    python migrations/run_migration.py --up       # Tạo bảng thực thể lõi
    python migrations/run_migration.py --seed     # Nạp dữ liệu mẫu
    python migrations/run_migration.py --down     # Rollback / Xóa bảng
    python migrations/run_migration.py --status   # Kiểm tra trạng thái các bảng
"""

import argparse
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

from app.model.database import get_engine

MIGRATION_DIR = Path(__file__).resolve().parent


def execute_sql_file(engine, file_path: Path):
    """Đọc và thực thi file SQL qua kết nối SQLAlchemy."""
    if not file_path.exists():
        print(f"[Error] Không tìm thấy file: {file_path}")
        return False

    print(f"[Migrate] Đang đọc file SQL: {file_path.name}...")
    sql_content = file_path.read_text(encoding="utf-8")

    try:
        if "ALTER TYPE" in sql_content.upper():
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.exec_driver_sql(sql_content)
        else:
            with engine.begin() as conn:
                conn.execute(text(sql_content))
        print(f"[Success] Đã thực thi thành công: {file_path.name}")
        return True
    except Exception as exc:
        print(f"[Failure] Lỗi khi thực thi {file_path.name}: {exc}")
        return False


def run_up():
    print("=" * 60)
    print(" BẮT ĐẦU MIGRATION: KHỞI TẠO CÁC BẢNG THỰC THỂ LÕI")
    print(f" Target DB: {get_engine().url.render_as_string(hide_password=True)}")
    print("=" * 60)
    engine = get_engine()

    if engine.dialect.name != "postgresql":
        print(
            "[Error] Dự án cần PostgreSQL + PostGIS; SQLite không hỗ trợ Geometry/JSONB."
        )
        return False
    for filename in (
        "001_initial_core_entities.sql",
        "002_seed_sample_data.sql",
        "003_transaction_and_wallet_entities.sql",
        "004_customer_api.sql",
        "006_driver_admin_api.sql",
        "007_auth_and_merchant_api.sql",
        "009_gps_tracking_and_dispatch_config.sql",
        "010_complete_features.sql",
        "011_ui_integration.sql",
        "012_dispatch_generations.sql",
        "013_maps_and_delivery_demo.sql",
        "014_driver_demo_orphan.sql",
        "015_auth_otp_and_kyc.sql",
        "016_seed_kyc_demo_data.sql",
        "017_security_session_and_kyc_hardening.sql",
        "018_accurate_dish_images.sql",
        "019_kyc_placeholder_illustrations.sql",
    ):
        if not execute_sql_file(engine, MIGRATION_DIR / filename):
            return False
    return True


def run_customer():
    """Nâng cấp DB đã có 001–003, không nạp lại seed."""
    return execute_sql_file(get_engine(), MIGRATION_DIR / "004_customer_api.sql")


def run_operations():
    """Nâng cấp API tài xế/admin/auth/merchant trên database đã có 001–004."""
    engine = get_engine()
    for filename in (
        "006_driver_admin_api.sql",
        "007_auth_and_merchant_api.sql",
        "009_gps_tracking_and_dispatch_config.sql",
        "010_complete_features.sql",
        "011_ui_integration.sql",
        "012_dispatch_generations.sql",
        "013_maps_and_delivery_demo.sql",
        "014_driver_demo_orphan.sql",
        "015_auth_otp_and_kyc.sql",
        "016_seed_kyc_demo_data.sql",
        "017_security_session_and_kyc_hardening.sql",
        "018_accurate_dish_images.sql",
        "019_kyc_placeholder_illustrations.sql",
    ):
        if not execute_sql_file(engine, MIGRATION_DIR / filename):
            return False
    return True


def run_seed():
    print("=" * 60)
    print(" NẠP DỮ LIỆU MẪU (SEEDING SAMPLE DATA)")
    print("=" * 60)
    engine = get_engine()
    for filename in (
        "002_seed_sample_data.sql",
        "003_transaction_and_wallet_entities.sql",
        "004_customer_api.sql",
        "006_driver_admin_api.sql",
        "007_auth_and_merchant_api.sql",
        "009_gps_tracking_and_dispatch_config.sql",
        "010_complete_features.sql",
        "011_ui_integration.sql",
        "012_dispatch_generations.sql",
        "013_maps_and_delivery_demo.sql",
        "014_driver_demo_orphan.sql",
        "015_auth_otp_and_kyc.sql",
        "005_customer_demo_voucher.sql",
        "016_seed_kyc_demo_data.sql",
        "017_security_session_and_kyc_hardening.sql",
        "018_accurate_dish_images.sql",
        "019_kyc_placeholder_illustrations.sql",
    ):
        if not execute_sql_file(engine, MIGRATION_DIR / filename):
            return False
    return True


def run_seed_full():
    """Nạp dữ liệu mẫu đầy đủ STT 21 (10 khách hàng, 3 nhà hàng, 5 tài xế, 50 món ăn)."""
    if not run_seed():
        return False
    return execute_sql_file(
        get_engine(), MIGRATION_DIR / "008_seed_full_sample_data.sql"
    )


def run_down():
    print("=" * 60)
    print(" ROLLBACK MIGRATION: XÓA CÁC BẢNG THỰC THỂ LÕI")
    print("=" * 60)
    engine = get_engine()
    if "postgresql" in engine.dialect.name.lower():
        sql_file = MIGRATION_DIR / "rollback_core_entities.sql"
        return execute_sql_file(engine, sql_file)
    print("[Error] Rollback yêu cầu PostgreSQL/PostGIS.")
    return False


def check_status():
    print("=" * 60)
    print(" KIỂM TRA TRẠNG THÁI CƠ SỞ DỮ LIỆU")
    print(f" Target DB: {get_engine().url.render_as_string(hide_password=True)}")
    print("=" * 60)
    try:
        engine = get_engine()
        inspector = inspect(engine)
        existing_tables = inspector.get_table_names()
        expected_tables = [
            "verification_documents",
            "otp_verifications",
            "payment_intents",
            "order_reviews",
            "login_attempts",
            "driver_location_logs",
            "system_configs",
            "revoked_tokens",
            "uploaded_files",
            "driver_offers",
            "audit_logs",
            "platform_fee_settings",
            "customer_cart_items",
            "customer_vouchers",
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

        print(
            f"\nKiểm tra toàn bộ {len(expected_tables)} bảng thực thể lõi & giao dịch:"
        )
        all_present = True
        for t in expected_tables:
            present = t in existing_tables
            status_icon = "✔ Tồn tại" if present else "✖ Chưa tạo"
            print(f"  [{status_icon}] {t}")
            if not present:
                all_present = False

        if all_present:
            print(
                f"\n>> Toàn bộ {len(expected_tables)} bảng thực thể lõi & giao dịch vận hành đã sẵn sàng!"
            )
        else:
            print(
                "\n>> Cần chạy --up cho DB mới --customer cho DB đã có 001–003, rồi --operations."
            )
        return all_present
    except Exception as exc:
        print(f"[Error] Không thể kết nối cơ sở dữ liệu: {exc}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Multi-Restaurant PostgreSQL/PostGIS Migration"
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--audit",
        action="store_true",
        help="Nâng cấp 012–014 cho DB đã có 011",
    )
    actions.add_argument("--up", action="store_true", help="Chạy migration tạo bảng")
    actions.add_argument(
        "--customer", action="store_true", help="Chỉ thêm migration 004 cho DB đã có"
    )
    actions.add_argument(
        "--operations",
        action="store_true",
        help="Thêm migration 006 cho tài xế/admin (DB đã có 004)",
    )
    actions.add_argument(
        "--seed", action="store_true", help="Chạy seed nạp dữ liệu mẫu"
    )
    actions.add_argument(
        "--seed-full",
        action="store_true",
        help="Nạp dữ liệu mẫu đầy đủ (10 khách, 3 quán, 5 tài xế, 50 món)",
    )
    actions.add_argument("--down", action="store_true", help="Rollback xóa bảng")
    actions.add_argument(
        "--status", action="store_true", help="Kiểm tra trạng thái bảng"
    )

    args = parser.parse_args()

    if args.audit:
        return (
            execute_sql_file(
                get_engine(), MIGRATION_DIR / "012_dispatch_generations.sql"
            )
            and execute_sql_file(
                get_engine(), MIGRATION_DIR / "013_maps_and_delivery_demo.sql"
            )
            and execute_sql_file(
                get_engine(), MIGRATION_DIR / "014_driver_demo_orphan.sql"
            )
            and execute_sql_file(
                get_engine(), MIGRATION_DIR / "015_auth_otp_and_kyc.sql"
            )
            and execute_sql_file(
                get_engine(), MIGRATION_DIR / "016_seed_kyc_demo_data.sql"
            )
            and execute_sql_file(
                get_engine(),
                MIGRATION_DIR / "017_security_session_and_kyc_hardening.sql",
            )
            and execute_sql_file(
                get_engine(),
                MIGRATION_DIR / "018_accurate_dish_images.sql",
            )
            and execute_sql_file(
                get_engine(),
                MIGRATION_DIR / "019_kyc_placeholder_illustrations.sql",
            )
        )
    elif args.up:
        return run_up()
    elif args.customer:
        return run_customer()
    elif args.operations:
        return run_operations()
    elif args.seed_full:
        return run_seed_full()
    elif args.seed:
        return run_seed()
    elif args.down:
        return run_down()
    elif args.status:
        return check_status()
    else:
        # Mặc định hiển thị status và hướng dẫn
        check_status()
        print("\nSử dụng các cờ lệnh sau:")
        print("  --up     : Tạo bảng lõi")
        print("  --seed   : Nạp dữ liệu mẫu")
        print("  --down   : Rollback xóa bảng")
        print("  --status : Kiểm tra trạng thái")


if __name__ == "__main__":
    sys.exit(1 if main() is False else 0)
