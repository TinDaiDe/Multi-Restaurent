"""STT 40: Bộ Test Cases tự động luồng giao dịch tài chính, nạp/trừ ví và đối soát COD.

Kiểm chứng:
1. Tính tổng tiền món, phụ phí tùy chọn (Size/Topping), phí vận chuyển theo cự ly và chiết khấu.
2. Bảo toàn dòng tiền giữa Khách hàng = Thực nhận Nhà hàng (85%) + Tài xế (90% ship) + Doanh thu Sàn.
3. Khóa nhận cuốc xe tự động khi số dư ví tài xế dưới ngưỡng 100.000đ và mở khóa khi nạp thêm.
4. Quyết toán thanh toán điện tử (VNPay) và khấu trừ thu hộ tiền mặt (COD) nguyên tử.
5. Xử lý ngoại lệ thiếu số dư khấu trừ COD, chống rút quá số dư và chống quyết toán trùng (Idempotency).
6. Chống tranh chấp giao dịch đồng thời (Race Condition) khi 20 luồng nạp/trừ ví cùng lúc.
"""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from app.services.billing_wallet_service import (
    BillingValidationError,
    BillingWalletService,
    CODSettlementBalanceException,
    DuplicateSettlementError,
    InsufficientWalletBalanceError,
    OrderLineInput,
    calculate_delivery_fee,
    calculate_order_quote,
)


def test_order_quote_pricing_and_commission_conservation():
    """Kiểm tra độ chính xác tính tiền đơn hàng, phí ship vượt 3km và bảo toàn dòng tiền."""
    items = [
        OrderLineInput(item_name="Cơm gà nướng mật ong", unit_price="52000", options_surcharge="25000", quantity=2),
        OrderLineInput(item_name="Trà đào cam sả", unit_price="30000", options_surcharge="0", quantity=1),
    ]
    # Subtotal = 2 * 77.000 + 30.000 = 184.000đ
    # Distance = 4.5 km -> 15.000 + (1.5 * 5.000) = 22.500đ
    # Discount = 10.000đ -> Total = 196.500đ
    quote = calculate_order_quote(items=items, distance_km="4.5", discount_amount="10000")

    assert quote.subtotal_amount == Decimal("184000.00")
    assert quote.delivery_fee == Decimal("22500.00")
    assert quote.discount_amount == Decimal("10000.00")
    assert quote.total_amount == Decimal("196500.00")

    # Hoa hồng quán 15% của 184.000 = 27.600 -> Quán thực nhận 156.400
    assert quote.restaurant_commission == Decimal("27600.00")
    assert quote.restaurant_net_payout == Decimal("156400.00")

    # Hoa hồng tài xế 10% của 22.500 = 2.250 -> Tài xế thực nhận 20.250
    assert quote.driver_commission == Decimal("2250.00")
    assert quote.driver_net_earning == Decimal("20250.00")

    # Sàn nhận: 27.600 + 2.250 - 10.000 (tài trợ voucher) = 19.850
    assert quote.platform_net_revenue == Decimal("19850.00")
    assert (
        quote.restaurant_net_payout + quote.driver_net_earning + quote.platform_net_revenue
        == quote.total_amount
    )


def test_driver_wallet_minimum_threshold_lock_and_topup_unlock():
    """STT 38 & STT 40: Khóa nhận cuốc khi số dư ví tài xế < 100.000đ và tự mở khóa khi nạp ví."""
    svc = BillingWalletService()
    drv = svc.register_wallet(wallet_id=10, user_id=3, owner_type="DRIVER", initial_balance="85000")
    assert drv.is_locked_for_dispatch is True

    # Nạp thêm 50.000đ -> Số dư 135.000đ >= 100.000đ -> Tự động mở khóa nhận cuốc
    svc.topup(wallet_id=10, amount="50000", tx_ref="TOPUP-001")
    assert drv.balance == Decimal("135000.00")
    assert drv.is_locked_for_dispatch is False

    # Rút 40.000đ -> Còn 95.000đ < 100.000đ -> Bị khóa nhận cuốc trở lại
    svc.withdraw(wallet_id=10, amount="40000", tx_ref="WD-001")
    assert drv.balance == Decimal("95000.00")
    assert drv.is_locked_for_dispatch is True

    # Chặn rút vượt số dư khả dụng
    with pytest.raises(InsufficientWalletBalanceError):
        svc.withdraw(wallet_id=10, amount="200000", tx_ref="WD-OVER")


def test_electronic_payment_and_cod_settlement_flows():
    """Kiểm thử đối soát song song đơn VNPay và đơn thu hộ tiền mặt COD."""
    svc = BillingWalletService()
    rest_w = svc.register_wallet(wallet_id=1, user_id=2, owner_type="RESTAURANT", initial_balance="1000000")
    drv_w = svc.register_wallet(wallet_id=2, user_id=3, owner_type="DRIVER", initial_balance="300000")

    quote = calculate_order_quote(
        items=[OrderLineInput("Cơm cá hồi", unit_price="100000", quantity=1)],
        distance_km="2.2",  # <= 3km -> ship 15.000đ
    )
    # Total = 115.000đ; Quán thực nhận = 85.000đ; Tài xế thực nhận = 13.500đ

    # 1. Thanh toán điện tử VNPay: Ví tài xế được CỘNG +13.500đ, Ví quán CỘNG +85.000đ
    svc.settle_completed_order("ORD-VNP-01", "VNPAY", quote, restaurant_wallet_id=1, driver_wallet_id=2)
    assert drv_w.balance == Decimal("313500.00")
    assert rest_w.balance == Decimal("1085000.00")

    # 2. Thanh toán tiền mặt COD: Tài xế cầm 115.000đ tiền mặt của khách, giữ 13.500đ thù lao,
    # ví tài xế bị KHẤU TRỪ (115.000 - 13.500) = 101.500đ -> còn 212.000đ; Ví quán CỘNG +85.000đ -> 1.170.000đ
    svc.settle_completed_order("ORD-COD-02", "COD", quote, restaurant_wallet_id=1, driver_wallet_id=2)
    assert drv_w.balance == Decimal("212000.00")
    assert rest_w.balance == Decimal("1170000.00")

    # 3. Chống quyết toán trùng lặp cùng một đơn (Idempotency)
    with pytest.raises(DuplicateSettlementError):
        svc.settle_completed_order("ORD-COD-02", "COD", quote, restaurant_wallet_id=1, driver_wallet_id=2)


def test_cod_insufficient_balance_exception_preserves_atomicity():
    """Ngoại lệ COD: Nếu ví tài xế không đủ tiền khấu trừ thu hộ, giao dịch bị từ chối nguyên tử."""
    svc = BillingWalletService()
    rest_w = svc.register_wallet(wallet_id=1, user_id=2, owner_type="RESTAURANT", initial_balance="500000")
    drv_w = svc.register_wallet(wallet_id=2, user_id=3, owner_type="DRIVER", initial_balance="120000")

    big_cod_quote = calculate_order_quote(
        items=[OrderLineInput("Combo Tiệc Gia Đình", unit_price="350000", quantity=1)],
        distance_km="2.0",
    )
    # Cần khấu trừ COD = 365.000 - 13.500 = 351.500đ > 120.000đ trong ví
    assert svc.can_driver_accept_order(driver_wallet_id=2, payment_method="COD", quote=big_cod_quote) is False

    with pytest.raises(CODSettlementBalanceException):
        svc.settle_completed_order("ORD-BIG-COD", "COD", big_cod_quote, restaurant_wallet_id=1, driver_wallet_id=2)

    # Đảm bảo số dư cả 2 ví hoàn toàn không bị thay đổi dở dang
    assert drv_w.balance == Decimal("120000.00")
    assert rest_w.balance == Decimal("500000.00")


def test_concurrent_wallet_transactions_thread_safety():
    """Kiểm thử 20 luồng đồng thời nạp & rút tiền không gây sai lệch số dư (Race Condition)."""
    svc = BillingWalletService()
    wallet = svc.register_wallet(wallet_id=99, user_id=3, owner_type="DRIVER", initial_balance="500000")

    def worker(idx: int):
        svc.topup(99, "15000", tx_ref=f"CONC-TOP-{idx}")
        svc.withdraw(99, "5000", tx_ref=f"CONC-WD-{idx}")

    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(worker, range(20)))

    # Mỗi worker cộng ròng +10.000đ * 20 = +200.000đ -> Kỳ vọng chính xác 700.000đ và 40 bản ghi ledger
    assert wallet.balance == Decimal("700000.00")
    assert len(wallet.ledger) == 40


def test_negative_inputs_rejected():
    """Đảm bảo mọi đầu vào số lượng <= 0 hoặc giá âm đều bị từ chối."""
    with pytest.raises(BillingValidationError):
        calculate_delivery_fee("-1.5")
    with pytest.raises(BillingValidationError):
        calculate_order_quote([OrderLineInput("Món lỗi", unit_price="50000", quantity=0)], distance_km="1.0")
