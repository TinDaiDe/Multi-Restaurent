"""Read-only diagnostic for the DATABASE_URL in this project's .env.

Run: python scripts/check_demo_accounts.py
Never seeds, changes passwords, or changes ownership.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select
from app.model.database import SessionLocal
from app.model.entities import User, Restaurant, Order
from app.services.auth import verify_password


class DemoAccountInspector:
    @staticmethod
    def show():
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        with SessionLocal() as db:
            emails = [
                "partner@bepnha.vn",
                "partner2@greenbowl.vn",
                "partner3@bunbocoba.vn",
                "khachhang@labep.vn",
            ]
            emails += [f"customer{i}@labep.vn" for i in range(2, 11)]
            print("TÀI KHOẢN MẪU TRONG DATABASE ĐANG CẤU HÌNH")
            for email in emails:
                user = db.scalar(select(User).where(User.email == email))
                if user is None:
                    print(f"{email} | CHƯA CÓ trong database này")
                    continue
                password = (
                    "12345678"
                    if verify_password("12345678", user.password_hash)
                    else "Đã đổi; không thể đọc lại mật khẩu"
                )
                store = db.scalar(
                    select(Restaurant).where(Restaurant.owner_id == user.id)
                )
                context = f" | Quán #{store.id}: {store.name}" if store else ""
                print(f"{email} | {password} | {user.status.value}{context}")
            print("\n10 ĐƠN GẦN NHẤT → QUÁN VÀ TÀI KHOẢN CHỦ QUÁN")
            rows = db.execute(
                select(Order, Restaurant, User.email)
                .join(Restaurant, Order.restaurant_id == Restaurant.id)
                .join(User, Restaurant.owner_id == User.id)
                .order_by(Order.created_at.desc())
                .limit(10)
            ).all()
            for order, store, email in rows:
                print(
                    f"{order.order_code} | {order.status.value} | Quán #{store.id}: {store.name} | {email}"
                )


if __name__ == "__main__":
    DemoAccountInspector.show()
