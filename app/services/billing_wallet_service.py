"""Dịch vụ Tính cước, Ví điện tử đối tác & Đối soát COD (Billing & Wallet Service).

Đáp ứng yêu cầu:
- FR-04, FR-05: Tính tổng tiền tạm tính, phụ phí topping, phí giao hàng theo km và khuyến mãi.
- FR-18: Quản lý ví tài xế, hạn mức số dư tối thiểu (khóa nhận cuốc khi dưới ngưỡng) và đối soát COD.
- FR-22: Cấu hình tỷ lệ hoa hồng nhà hàng (15%) và chiết khấu chuyến tài xế (10%).
- NFR-04: Xử lý giao dịch nguyên tử (thread-safe lock), chống quyết toán trùng (idempotency) và bảo toàn dòng tiền.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import threading
from typing import Dict, List, Optional, Set


VND_QUANT = Decimal("0.01")


def to_money(value: Decimal | int | float | str) -> Decimal:
    """Chuẩn hóa số tiền về Decimal độ chính xác 2 chữ số thập phân (ROUND_HALF_UP)."""
    return Decimal(str(value)).quantize(VND_QUANT, rounding=ROUND_HALF_UP)


class BillingValidationError(ValueError):
    """Ngoại lệ dữ liệu đầu vào thanh toán không hợp lệ."""


class InsufficientWalletBalanceError(RuntimeError):
    """Ngoại lệ số dư khả dụng trong ví không đủ để rút hoặc khấu trừ."""


class CODSettlementBalanceException(RuntimeError):
    """Ngoại lệ số dư ví tài xế không đủ để khấu trừ tiền thu hộ COD."""


class DuplicateSettlementError(RuntimeError):
    """Ngoại lệ ngăn chặn quyết toán trùng lặp cùng một mã đơn hàng (Idempotency)."""


@dataclass(frozen=True)
class PricingConfig:
    """Cấu hình biểu phí vận chuyển và chiết khấu hoa hồng toàn sàn (FR-22)."""

    base_delivery_fee: Decimal = Decimal("15000.00")
    base_distance_km: Decimal = Decimal("3.0")
    extra_km_fee: Decimal = Decimal("5000.00")
    restaurant_commission_rate: Decimal = Decimal("0.15")  # 15% doanh thu món
    driver_commission_rate: Decimal = Decimal("0.10")      # 10% phí vận chuyển
    min_driver_wallet_balance: Decimal = Decimal("100000.00")


@dataclass(frozen=True)
class OrderLineInput:
    """Dữ liệu đầu vào từng dòng món ăn trong giỏ hàng."""

    item_name: str
    unit_price: Decimal | int | float | str
    quantity: int
    options_surcharge: Decimal | int | float | str = Decimal("0.00")


@dataclass(frozen=True)
class OrderQuote:
    """Kết quả bóc tách chi tiết tài chính của một đơn hàng."""

    subtotal_amount: Decimal
    delivery_fee: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    restaurant_commission: Decimal
    restaurant_net_payout: Decimal
    driver_commission: Decimal
    driver_net_earning: Decimal
    platform_net_revenue: Decimal


@dataclass
class WalletTransactionRecord:
    """Bản ghi biến động số dư ví đối tác."""

    tx_ref: str
    tx_type: str
    amount: Decimal
    balance_before: Decimal
    balance_after: Decimal
    order_code: Optional[str] = None
    note: str = ""


@dataclass
class WalletAccount:
    """Tài khoản ví điện tử của Tài xế / Nhà hàng / Khách hàng."""

    wallet_id: int
    user_id: int
    owner_type: str  # 'DRIVER' | 'RESTAURANT' | 'CUSTOMER'
    balance: Decimal = Decimal("0.00")
    locked_balance: Decimal = Decimal("0.00")
    min_required_balance: Decimal = Decimal("100000.00")
    is_locked_for_dispatch: bool = False
    ledger: List[WalletTransactionRecord] = field(default_factory=list)

    @property
    def available_balance(self) -> Decimal:
        return to_money(self.balance - self.locked_balance)

    def refresh_dispatch_lock(self) -> None:
        """Tự động khóa/mở quyền nhận cuốc xe nếu là ví Tài xế (STT 38 & STT 40)."""
        if self.owner_type == "DRIVER":
            self.is_locked_for_dispatch = self.available_balance < self.min_required_balance


def calculate_delivery_fee(
    distance_km: Decimal | int | float | str,
    config: PricingConfig = PricingConfig(),
) -> Decimal:
    """Tính phí giao hàng theo cự ly thực tế (15.000đ cho 3km đầu + 5.000đ/km tiếp theo)."""
    dist = Decimal(str(distance_km))
    if dist < Decimal("0"):
        raise BillingValidationError("Quãng đường giao hàng không được âm.")
    if dist <= config.base_distance_km:
        return to_money(config.base_delivery_fee)
    extra_km = dist - config.base_distance_km
    return to_money(config.base_delivery_fee + extra_km * config.extra_km_fee)


def calculate_order_quote(
    items: List[OrderLineInput],
    distance_km: Decimal | int | float | str,
    discount_amount: Decimal | int | float | str = Decimal("0.00"),
    config: PricingConfig = PricingConfig(),
) -> OrderQuote:
    """Tính toán toàn bộ giá trị đơn hàng, chiết khấu hoa hồng và thực nhận các bên."""
    if not items:
        raise BillingValidationError("Đơn hàng phải có ít nhất 1 món ăn.")

    subtotal = Decimal("0.00")
    for line in items:
        if line.quantity <= 0:
            raise BillingValidationError(f"Số lượng món '{line.item_name}' phải lớn hơn 0.")
        u_price = to_money(line.unit_price)
        surcharge = to_money(line.options_surcharge)
        if u_price < Decimal("0") or surcharge < Decimal("0"):
            raise BillingValidationError(f"Đơn giá hoặc phụ phí của '{line.item_name}' không được âm.")
        subtotal += (u_price + surcharge) * Decimal(line.quantity)

    subtotal = to_money(subtotal)
    delivery_fee = calculate_delivery_fee(distance_km, config=config)
    raw_discount = to_money(discount_amount)
    if raw_discount < Decimal("0"):
        raise BillingValidationError("Số tiền giảm giá không được âm.")

    gross_total = subtotal + delivery_fee
    applied_discount = min(raw_discount, gross_total)
    total_amount = to_money(gross_total - applied_discount)

    restaurant_commission = to_money(subtotal * config.restaurant_commission_rate)
    restaurant_net_payout = to_money(subtotal - restaurant_commission)

    driver_commission = to_money(delivery_fee * config.driver_commission_rate)
    driver_net_earning = to_money(delivery_fee - driver_commission)

    # Doanh thu ròng của sàn (đã tài trợ phần mã giảm giá toàn sàn nếu có)
    platform_net_revenue = to_money(restaurant_commission + driver_commission - applied_discount)

    return OrderQuote(
        subtotal_amount=subtotal,
        delivery_fee=delivery_fee,
        discount_amount=applied_discount,
        total_amount=total_amount,
        restaurant_commission=restaurant_commission,
        restaurant_net_payout=restaurant_net_payout,
        driver_commission=driver_commission,
        driver_net_earning=driver_net_earning,
        platform_net_revenue=platform_net_revenue,
    )


class BillingWalletService:
    """Quản lý giao dịch ví điện tử an toàn luồng (Thread-safe) và đối soát COD."""

    def __init__(self, config: PricingConfig = PricingConfig()) -> None:
        self.config = config
        self._wallets: Dict[int, WalletAccount] = {}
        self._locks: Dict[int, threading.RLock] = {}
        self._global_lock = threading.Lock()
        self._settled_orders: Set[str] = set()

    def register_wallet(
        self,
        wallet_id: int,
        user_id: int,
        owner_type: str,
        initial_balance: Decimal | int | float | str = Decimal("0.00"),
        min_required_balance: Optional[Decimal | int | float | str] = None,
    ) -> WalletAccount:
        """Khởi tạo ví cho đối tác hoặc khách hàng."""
        bal = to_money(initial_balance)
        if bal < Decimal("0"):
            raise BillingValidationError("Số dư khởi tạo không được âm.")
        min_bal = (
            to_money(min_required_balance)
            if min_required_balance is not None
            else (self.config.min_driver_wallet_balance if owner_type == "DRIVER" else Decimal("0.00"))
        )
        acc = WalletAccount(
            wallet_id=wallet_id,
            user_id=user_id,
            owner_type=owner_type,
            balance=bal,
            min_required_balance=min_bal,
        )
        acc.refresh_dispatch_lock()
        with self._global_lock:
            self._wallets[wallet_id] = acc
            self._locks[wallet_id] = threading.RLock()
        return acc

    def get_wallet(self, wallet_id: int) -> WalletAccount:
        if wallet_id not in self._wallets:
            raise KeyError(f"Không tìm thấy ví wallet_id={wallet_id}.")
        return self._wallets[wallet_id]

    def topup(self, wallet_id: int, amount: Decimal | int | float | str, tx_ref: str, note: str = "Nạp tiền vào ví") -> WalletAccount:
        """Nạp tiền vào ví và tự động mở khóa nhận cuốc nếu vượt ngưỡng tối thiểu."""
        amt = to_money(amount)
        if amt <= Decimal("0"):
            raise BillingValidationError("Số tiền nạp phải lớn hơn 0.")
        wallet = self.get_wallet(wallet_id)
        with self._locks[wallet_id]:
            before = wallet.balance
            wallet.balance = to_money(before + amt)
            wallet.refresh_dispatch_lock()
            wallet.ledger.append(
                WalletTransactionRecord(
                    tx_ref=tx_ref,
                    tx_type="TOPUP",
                    amount=amt,
                    balance_before=before,
                    balance_after=wallet.balance,
                    note=note,
                )
            )
            return wallet

    def withdraw(self, wallet_id: int, amount: Decimal | int | float | str, tx_ref: str, note: str = "Rút tiền về ngân hàng") -> WalletAccount:
        """Rút tiền khỏi ví (chặn rút quá số dư khả dụng)."""
        amt = to_money(amount)
        if amt <= Decimal("0"):
            raise BillingValidationError("Số tiền rút phải lớn hơn 0.")
        wallet = self.get_wallet(wallet_id)
        with self._locks[wallet_id]:
            if wallet.available_balance < amt:
                raise InsufficientWalletBalanceError(
                    f"Số dư khả dụng ({wallet.available_balance}) không đủ để rút ({amt})."
                )
            before = wallet.balance
            wallet.balance = to_money(before - amt)
            wallet.refresh_dispatch_lock()
            wallet.ledger.append(
                WalletTransactionRecord(
                    tx_ref=tx_ref,
                    tx_type="WITHDRAW",
                    amount=-amt,
                    balance_before=before,
                    balance_after=wallet.balance,
                    note=note,
                )
            )
            return wallet

    def can_driver_accept_order(
        self,
        driver_wallet_id: int,
        payment_method: str,
        quote: OrderQuote,
    ) -> bool:
        """Kiểm tra điều kiện ví tài xế trước khi gán chuyến (đặc biệt với đơn thu hộ COD)."""
        wallet = self.get_wallet(driver_wallet_id)
        wallet.refresh_dispatch_lock()
        if wallet.is_locked_for_dispatch:
            return False
        if payment_method.upper() == "COD":
            cod_deduction_needed = to_money(quote.total_amount - quote.driver_net_earning)
            return wallet.available_balance >= cod_deduction_needed
        return True

    def settle_completed_order(
        self,
        order_code: str,
        payment_method: str,
        quote: OrderQuote,
        restaurant_wallet_id: int,
        driver_wallet_id: int,
    ) -> Dict[str, Decimal]:
        """Quyết toán nguyên tử đơn hàng hoàn tất cho Nhà hàng, Tài xế và Sàn."""
        method = payment_method.upper()
        if method not in {"COD", "VNPAY", "MOMO", "WALLET"}:
            raise BillingValidationError(f"Phương thức thanh toán không hỗ trợ: {payment_method}")

        rest_wallet = self.get_wallet(restaurant_wallet_id)
        drv_wallet = self.get_wallet(driver_wallet_id)

        # Khóa theo thứ tự wallet_id tăng dần để tránh Deadlock khi chạy đa luồng
        first_id, second_id = sorted([restaurant_wallet_id, driver_wallet_id])
        with self._locks[first_id], self._locks[second_id]:
            with self._global_lock:
                if order_code in self._settled_orders:
                    raise DuplicateSettlementError(f"Đơn hàng {order_code} đã được quyết toán trước đó.")

            if method == "COD":
                # Tài xế thu mặt total_amount từ khách, giữ lại driver_net_earning, nộp phần còn lại về sàn
                cod_deduction = to_money(quote.total_amount - quote.driver_net_earning)
                if drv_wallet.available_balance < cod_deduction:
                    raise CODSettlementBalanceException(
                        f"Ví tài xế ({drv_wallet.available_balance}) không đủ khấu trừ tiền thu hộ COD ({cod_deduction}) cho đơn {order_code}."
                    )
                drv_before = drv_wallet.balance
                drv_wallet.balance = to_money(drv_before - cod_deduction)
                drv_wallet.refresh_dispatch_lock()
                drv_wallet.ledger.append(
                    WalletTransactionRecord(
                        tx_ref=f"COD-{order_code}",
                        tx_type="COD_DEDUCTION",
                        amount=-cod_deduction,
                        balance_before=drv_before,
                        balance_after=drv_wallet.balance,
                        order_code=order_code,
                        note=f"Khấu trừ thu hộ COD đơn {order_code} (đã cấn trừ thù lao {quote.driver_net_earning})",
                    )
                )
            else:
                # Thanh toán điện tử: Sàn đã thu tiền, cộng thù lao ròng vào ví Tài xế
                drv_before = drv_wallet.balance
                drv_wallet.balance = to_money(drv_before + quote.driver_net_earning)
                drv_wallet.refresh_dispatch_lock()
                drv_wallet.ledger.append(
                    WalletTransactionRecord(
                        tx_ref=f"EARN-{order_code}",
                        tx_type="DELIVERY_EARNING",
                        amount=quote.driver_net_earning,
                        balance_before=drv_before,
                        balance_after=drv_wallet.balance,
                        order_code=order_code,
                        note=f"Cộng thù lao giao đơn {order_code} ({method})",
                    )
                )

            # Cộng doanh thu ròng sau chiết khấu 15% vào ví Nhà hàng
            rest_before = rest_wallet.balance
            rest_wallet.balance = to_money(rest_before + quote.restaurant_net_payout)
            rest_wallet.ledger.append(
                WalletTransactionRecord(
                    tx_ref=f"PAYOUT-{order_code}",
                    tx_type="RESTAURANT_PAYOUT",
                    amount=quote.restaurant_net_payout,
                    balance_before=rest_before,
                    balance_after=rest_wallet.balance,
                    order_code=order_code,
                    note=f"Cộng doanh thu ròng đơn {order_code} (sau chiết khấu 15%)",
                )
            )

            with self._global_lock:
                self._settled_orders.add(order_code)

        # Kiểm chứng bất biến bảo toàn dòng tiền
        assert to_money(
            quote.restaurant_net_payout + quote.driver_net_earning + quote.platform_net_revenue
        ) == quote.total_amount

        return {
            "total_amount": quote.total_amount,
            "restaurant_net_payout": quote.restaurant_net_payout,
            "driver_net_earning": quote.driver_net_earning,
            "platform_net_revenue": quote.platform_net_revenue,
            "driver_wallet_after": drv_wallet.balance,
            "restaurant_wallet_after": rest_wallet.balance,
        }
