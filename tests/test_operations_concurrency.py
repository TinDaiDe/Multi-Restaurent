"""Real PostgreSQL sessions/threads; no mocked locking or wallet writes."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.model.entities import (
    Delivery,
    DeliveryStatus,
    Driver,
    Order,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    User,
    UserRole,
    Wallet,
    WalletOwner,
    WalletTransaction,
    WalletTxType,
    utcnow,
)
from app.model.operations import DriverOffer
from app.services.driver import respond, complete
from app.services.admin import cancel_order


def context(engine, *, assigned=False, prepaid=False):
    factory = sessionmaker(bind=engine)
    with factory() as db:
        people = []
        for role in (UserRole.CUSTOMER, UserRole.DRIVER, UserRole.DRIVER):
            suffix = uuid4().hex[:10]
            person = User(
                full_name="Concurrent " + suffix,
                email=suffix + "@example.com",
                phone="07" + str(int(suffix, 16))[:12],
                password_hash="-",
                role=role,
            )
            db.add(person)
            db.flush()
            people.append(person.id)
        driver_ids = []
        for user_id in people[1:]:
            driver = Driver(
                user_id=user_id,
                license_plate="race-test",
                is_online=True,
                is_busy=False,
                current_latitude=10.778921,
                current_longitude=106.691405,
                last_active_at=utcnow(),
            )
            db.add(driver)
            db.flush()
            driver_ids.append(driver.id)
            db.add(
                Wallet(
                    user_id=user_id,
                    owner_type=WalletOwner.DRIVER,
                    balance=1000000,
                    locked_balance=(
                        51500
                        if assigned and user_id == people[1] and not prepaid
                        else 0
                    ),
                )
            )
        order = Order(
            order_code="RACE-" + uuid4().hex[:20],
            customer_id=people[0],
            restaurant_id=1,
            driver_id=driver_ids[0] if assigned else None,
            status=OrderStatus.DELIVERING if assigned else OrderStatus.READY_FOR_PICKUP,
            payment_method=PaymentMethod.VNPAY if prepaid else PaymentMethod.COD,
            payment_status=PaymentStatus.PAID if prepaid else PaymentStatus.UNPAID,
            subtotal_amount=50000,
            delivery_fee=15000,
            discount_amount=0,
            total_amount=65000,
            restaurant_commission_rate=Decimal(".15"),
            driver_commission_rate=Decimal(".10"),
            delivery_address="Race test address",
            delivery_latitude=10.778921,
            delivery_longitude=106.691405,
        )
        db.add(order)
        db.flush()
        order_id = order.id
        db.add(
            Delivery(
                order_id=order_id,
                driver_id=driver_ids[0] if assigned else None,
                status=(
                    DeliveryStatus.PICKED_UP
                    if assigned
                    else DeliveryStatus.BROADCASTING
                ),
                shipping_fee=15000,
                driver_net_earning=13500,
                assigned_at=utcnow() if assigned else None,
                arrived_at_store_at=utcnow() if assigned else None,
                picked_up_at=utcnow() if assigned else None,
                cod_reserved_amount=51500 if assigned and not prepaid else 0,
            )
        )
        db.add(
            Payment(
                order_id=order_id,
                payer_id=people[0],
                transaction_ref="RACE-PAY-" + uuid4().hex,
                method=order.payment_method,
                status=order.payment_status,
                amount=65000,
            )
        )
        for driver_id in driver_ids:
            db.add(
                DriverOffer(
                    order_id=order_id,
                    driver_id=driver_id,
                    status="OFFERED",
                    expires_at=utcnow() + timedelta(seconds=30),
                )
            )
        db.commit()
    return factory, people, driver_ids, order_id


def parallel(calls):
    barrier = Barrier(len(calls))

    def invoke(call):
        barrier.wait(timeout=10)
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(invoke, calls))


def test_two_drivers_cannot_both_accept_same_order(engine):
    factory, people, driver_ids, order_id = context(engine)

    def attempt(user_id):
        def call():
            with factory() as db:
                try:
                    respond(db, db.get(User, user_id), order_id, "ACCEPT")
                    return "ACCEPTED"
                except HTTPException as exc:
                    db.rollback()
                    return exc.status_code

        return call

    assert sorted(parallel([attempt(people[1]), attempt(people[2])]), key=str) == [
        409,
        "ACCEPTED",
    ]
    with factory() as db:
        order = db.get(Order, order_id)
        assert order.driver_id in driver_ids
        assert (
            db.scalar(
                select(func.count())
                .select_from(DriverOffer)
                .where(
                    DriverOffer.order_id == order_id, DriverOffer.status == "ACCEPTED"
                )
            )
            == 1
        )
        assert (
            sum(
                db.scalars(
                    select(Wallet.locked_balance).where(Wallet.user_id.in_(people[1:]))
                )
            )
            == 51500
        )


def test_parallel_completion_settles_once(engine):
    factory, people, _, order_id = context(engine, assigned=True)

    def call():
        with factory() as db:
            return complete(db, db.get(User, people[1]), order_id, cod_collected=True)[
                "idempotent"
            ]

    assert sorted(parallel([call, call])) == [False, True]
    with factory() as db:
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == people[1]))
        assert wallet.balance == 948500 and wallet.locked_balance == 0
        assert (
            db.scalar(
                select(func.count())
                .select_from(WalletTransaction)
                .where(WalletTransaction.order_id == order_id)
            )
            == 3
        )
        assert db.get(Order, order_id).status == OrderStatus.COMPLETED


def test_parallel_admin_refunds_credit_once(engine):
    factory, people, _, order_id = context(engine, prepaid=True)

    def call():
        with factory() as db:
            return cancel_order(
                db, db.get(User, 1), order_id, "Concurrent refund test"
            )["idempotent"]

    assert sorted(parallel([call, call])) == [False, True]
    with factory() as db:
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == people[0]))
        assert wallet.balance == 65000
        assert (
            db.scalar(
                select(func.count())
                .select_from(WalletTransaction)
                .where(
                    WalletTransaction.order_id == order_id,
                    WalletTransaction.tx_type == WalletTxType.REFUND,
                )
            )
            == 1
        )


def test_admin_cancel_racing_delivery_keeps_one_financial_outcome(engine):
    factory, people, _, order_id = context(engine, assigned=True)

    def operation(kind):
        def call():
            with factory() as db:
                try:
                    if kind == "complete":
                        complete(
                            db, db.get(User, people[1]), order_id, cod_collected=True
                        )
                    else:
                        cancel_order(
                            db, db.get(User, 1), order_id, "Race with driver completion"
                        )
                    return kind
                except HTTPException as exc:
                    db.rollback()
                    return exc.status_code

        return call

    results = parallel([operation("complete"), operation("cancel")])
    assert results.count(409) == 1
    with factory() as db:
        order = db.get(Order, order_id)
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == people[1]))
        assert wallet.locked_balance == 0
        postings = db.scalar(
            select(func.count())
            .select_from(WalletTransaction)
            .where(WalletTransaction.order_id == order_id)
        )
        if order.status == OrderStatus.COMPLETED:
            assert wallet.balance == 948500 and postings == 3
        else:
            assert order.status == OrderStatus.CANCELLED
            assert wallet.balance == 1000000 and postings == 0


def test_customer_cancel_racing_merchant_accept_has_one_winner(engine):
    from app.services import customer, merchant
    from app.model.entities import Restaurant

    factory, people, _, order_id = context(engine, prepaid=True)
    with factory() as db:
        db.get(Order, order_id).status = OrderStatus.PENDING_CONFIRMATION
        db.commit()

    def cancellation():
        with factory() as db:
            try:
                customer.cancel_order(db, db.get(User, people[0]), order_id, "Đặt nhầm")
                return "CANCELLED"
            except HTTPException as exc:
                db.rollback()
                return exc.status_code

    def acceptance():
        with factory() as db:
            try:
                merchant.transition_order(
                    db, db.get(Restaurant, 1), 2, str(order_id), "PREPARING"
                )
                return "PREPARING"
            except HTTPException as exc:
                db.rollback()
                return exc.status_code

    results = parallel([cancellation, acceptance])
    with factory() as db:
        state = db.get(Order, order_id).status
        if state == OrderStatus.CANCELLED:
            assert sorted(results, key=str) == [400, "CANCELLED"]
        else:
            assert state == OrderStatus.PREPARING and sorted(results, key=str) == [
                409,
                "PREPARING",
            ]
        refund = db.scalar(
            select(func.count(WalletTransaction.id)).where(
                WalletTransaction.order_id == order_id,
                WalletTransaction.tx_type == WalletTxType.REFUND,
            )
        )
        assert refund == (1 if state == OrderStatus.CANCELLED else 0)


def test_concurrent_wallet_withdraw_never_overdraws(engine, monkeypatch):
    from Routers.WalletAPI import WalletAmountPayload, withdraw_wallet

    monkeypatch.setenv("ENABLE_SANDBOX_WALLET", "true")
    factory = sessionmaker(bind=engine)
    with factory() as db:
        suffix = uuid4().hex[:10]
        user = User(
            full_name="Withdraw Race " + suffix,
            email=f"w_{suffix}@example.com",
            phone="08" + str(int(suffix, 16))[:10],
            password_hash="-",
            role=UserRole.DRIVER,
        )
        db.add(user)
        db.flush()
        uid = user.id
        db.add(
            Wallet(
                user_id=uid,
                owner_type=WalletOwner.DRIVER,
                balance=100000,
                locked_balance=0,
            )
        )
        db.commit()

    def attempt():
        with factory() as db:
            try:
                withdraw_wallet(
                    WalletAmountPayload(amount=80000, note="Rút song song"),
                    user=db.get(User, uid),
                    db=db,
                )
                return 200
            except HTTPException as exc:
                db.rollback()
                return exc.status_code

    results = parallel([attempt, attempt])
    assert sorted(results) == [200, 409]
    with factory() as db:
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == uid))
        assert wallet.balance == 20000


def test_concurrent_voucher_checkout_respects_usage_limit(engine):
    from app.model.customer import CartItem, Voucher
    from app.schemas.customer import CreateOrder, DeliveryAddress
    from app.services import customer

    factory = sessionmaker(bind=engine)
    code = "RACEV" + uuid4().hex[:8].upper()
    customer_ids = []
    with factory() as db:
        db.add(
            Voucher(
                code=code,
                discount_type="FIXED",
                amount=10000,
                min_subtotal=0,
                usage_limit=1,
                used_count=0,
                is_active=True,
                starts_at=utcnow() - timedelta(hours=1),
                expires_at=utcnow() + timedelta(hours=1),
            )
        )
        for _ in range(2):
            suffix = uuid4().hex[:10]
            cust = User(
                full_name="Voucher Race " + suffix,
                email=f"v_{suffix}@example.com",
                phone="03" + str(int(suffix, 16))[:10],
                password_hash="-",
                role=UserRole.CUSTOMER,
            )
            db.add(cust)
            db.flush()
            customer_ids.append(cust.id)
            db.add(
                CartItem(
                    customer_id=cust.id,
                    dish_id=1,
                    quantity=1,
                    selected_toppings=[{"group": "Khẩu phần", "option": "Lớn"}],
                    note="",
                )
            )
        db.commit()

    def checkout_one(cid: int):
        with factory() as db:
            try:
                customer.checkout(
                    db,
                    db.get(User, cid),
                    CreateOrder(
                        delivery_address=DeliveryAddress(
                            address="19 Nguyễn Hữu Thọ, Quận 7, TP.HCM",
                            latitude=10.7322,
                            longitude=106.6994,
                        ),
                        payment_method="COD",
                        voucher_code=code,
                    ),
                )
                return 201
            except HTTPException as exc:
                db.rollback()
                return exc.status_code

    results = parallel(
        [lambda: checkout_one(customer_ids[0]), lambda: checkout_one(customer_ids[1])]
    )
    assert results.count(201) == 1
    assert any(code_val in (400, 409, 422) for code_val in results if code_val != 201)
    with factory() as db:
        v = db.scalar(select(Voucher).where(Voucher.code == code))
        assert v.used_count == 1
