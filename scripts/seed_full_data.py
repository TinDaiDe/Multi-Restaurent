"""Script Seeder tự động nạp đầy đủ dữ liệu mẫu kiểm thử (STT 21).

Đảm bảo tối thiểu: 10 Khách hàng, 3 Nhà hàng, 5 Tài xế, 50 Món ăn.
Cách chạy: python scripts/seed_full_data.py
"""
from pathlib import Path
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import func, select, text

from app.model.database import get_engine
from app.model.entities import Driver, FoodItem, Restaurant, User, UserRole


def seed_full_database(engine=None) -> dict:
    target_engine = engine or get_engine()
    sql_path = ROOT / "migrations" / "008_seed_full_sample_data.sql"
    sql_text = sql_path.read_text(encoding="utf-8")

    with target_engine.begin() as conn:
        for file_name in ("002_seed_sample_data.sql", "008_seed_full_sample_data.sql"):
            path = ROOT / "migrations" / file_name
            if path.exists():
                conn.execute(text(path.read_text(encoding="utf-8")))

    with target_engine.connect() as conn:
        customers = conn.scalar(select(func.count()).select_from(User).where(User.role == UserRole.CUSTOMER))
        restaurants = conn.scalar(select(func.count()).select_from(Restaurant))
        drivers = conn.scalar(select(func.count()).select_from(Driver))
        dishes = conn.scalar(select(func.count()).select_from(FoodItem))

    summary = {
        "customers": int(customers or 0),
        "restaurants": int(restaurants or 0),
        "drivers": int(drivers or 0),
        "food_items": int(dishes or 0),
        "sql_bytes": len(sql_text.encode("utf-8")),
    }
    return summary


if __name__ == "__main__":
    result = seed_full_database()
    print("=== HOÀN TẤT SEED DỮ LIỆU MẪU ĐẦY ĐỦ (STT 21) ===")
    print(f"- Khách hàng (CUSTOMER) : {result['customers']} (Yêu cầu >= 10)")
    print(f"- Nhà hàng (RESTAURANT) : {result['restaurants']} (Yêu cầu >= 3)")
    print(f"- Tài xế (DRIVER)       : {result['drivers']} (Yêu cầu >= 5)")
    print(f"- Món ăn (FOOD_ITEMS)   : {result['food_items']} (Yêu cầu >= 50)")
