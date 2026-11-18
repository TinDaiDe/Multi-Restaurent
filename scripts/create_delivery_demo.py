"""Local development only: create a fresh driver and a READY_FOR_PICKUP trip.

This simulates restaurant preparation (and, with --prepaid, payment callback).
It does not change the existing customer's cart or any existing trip/balance.
"""
import argparse
import json
from pathlib import Path
import secrets
import sys
from uuid import uuid4
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.model.database import SessionLocal
from app.model.entities import (Delivery, DeliveryStatus, Driver, Order, OrderItem, OrderStatus, Payment,
                                PaymentMethod, PaymentStatus, User, UserRole, WalletOwner, WalletTxType, utcnow)
from app.services.auth import issue_token, require_customer
from app.services.customer import active_dish, base_price, validate_selections
from app.services.driver import issue_offers
from app.services.fees import get_fees, money, shipping_fee
from app.services.finance import wallets_for, post
from app.services.audit import record


def create_demo(prepaid=False):
    # Validate token configuration before writing any records.
    customer_token, admin_token = issue_token(4), issue_token(1)
    with SessionLocal() as db:
        require_customer(db, 4)
        admin = db.get(User, 1)
        if not admin or admin.role != UserRole.ADMIN:
            raise ValueError("Cần chạy --up/--seed để có admin=1 và customer=4.")
        dish = active_dish(db, 1, ordering=True)
        config = get_fees(db)
        suffix = uuid4().hex[:10]
        user = User(full_name="Tài xế Demo " + suffix, email="demo-driver-" + suffix + "@example.com",
                    phone="09" + str(secrets.randbelow(100000000)).zfill(8), password_hash="!demo-no-login", role=UserRole.DRIVER)
        db.add(user)
        db.flush()
        driver = Driver(user_id=user.id, license_plate="59-DEMO-" + suffix[:4], is_online=False,
                        current_latitude=dish.restaurant.latitude, current_longitude=dish.restaurant.longitude, last_active_at=None)
        db.add(driver)
        wallet = wallets_for(db, {user.id: WalletOwner.DRIVER})[user.id]
        post(db, wallet, None, WalletTxType.TOPUP, 500000, "Số dư mô phỏng cho demo local")
        driver.wallet_balance = wallet.balance
        chosen = []
        for group in (dish.options_schema or {}).get("groups", []):
            minimum = group.get("min_select", 1 if group.get("required") else 0)
            chosen.extend({"group": group["name"], "option": opt["title"]} for opt in group["options"][:minimum])
        snapshot, surcharge = validate_selections(dish, chosen)
        subtotal, fee = money(base_price(dish) + surcharge), shipping_fee(config, 0)
        method, status = (PaymentMethod.VNPAY, PaymentStatus.PAID) if prepaid else (PaymentMethod.COD, PaymentStatus.UNPAID)
        order = Order(order_code="DEMO-" + uuid4().hex[:20], customer_id=4, restaurant_id=dish.restaurant_id,
                      status=OrderStatus.READY_FOR_PICKUP, payment_method=method, payment_status=status,
                      subtotal_amount=subtotal, delivery_fee=fee, discount_amount=0, total_amount=subtotal + fee,
                      restaurant_commission_rate=config.restaurant_commission_rate, driver_commission_rate=config.driver_commission_rate,
                      delivery_address="Điểm giao mô phỏng: " + dish.restaurant.address,
                      delivery_latitude=dish.restaurant.latitude, delivery_longitude=dish.restaurant.longitude,
                      customer_note="Demo local, không phải đơn thật", confirmed_at=utcnow(), prepared_at=utcnow())
        db.add(order)
        db.flush()
        db.add_all([
            OrderItem(order_id=order.id, food_item_id=dish.id, item_name_snapshot=dish.name, unit_price=base_price(dish),
                      options_selected=snapshot, options_surcharge=surcharge, quantity=1, line_total=subtotal),
            Payment(order_id=order.id, payer_id=4, transaction_ref="DEMO-PAY-" + uuid4().hex,
                    method=method, status=status, amount=order.total_amount, paid_at=utcnow() if prepaid else None),
            Delivery(order_id=order.id, status=DeliveryStatus.BROADCASTING, distance_km=0, shipping_fee=fee,
                     driver_net_earning=money(fee * (1 - config.driver_commission_rate))),
        ])
        db.flush()
        issue_offers(db, driver)
        record(db, 1, "DEMO_DELIVERY_CREATED", "order", order.id, after={"driver_user_id": user.id, "prepaid_simulation": prepaid})
        db.commit()
        return {"order_id": order.id, "driver_user_id": user.id, "driver_id": driver.id,
                "driver_token": issue_token(user.id), "admin_token": admin_token, "customer_token": customer_token,
                "location": {"latitude": float(driver.current_latitude), "longitude": float(driver.current_longitude)},
                "note": "Nhập token xong: bật online rồi POST GPS để nhận lời mời có hạn 30 giây. Chọn order_id có trong offers."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tạo driver và cuốc mô phỏng mới để thử 33–39; chỉ dùng local dev")
    parser.add_argument("--prepaid", action="store_true", help="Mô phỏng đơn trả trước đã PAID, không gọi cổng thanh toán thật")
    print(json.dumps(create_demo(parser.parse_args().prepaid), ensure_ascii=False, indent=2))
