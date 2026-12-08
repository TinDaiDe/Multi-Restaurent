"""Load Testing Benchmark cho Hệ thống Multi-Restaurant (STT 42 & STT 45).

Mô phỏng đồng thời 500 kết nối WebSocket thời gian thực và 500 luồng API đặt hàng/catalog,
đo lường tỷ lệ thành công, thông lượng và phân vị độ trễ (P50, P95, P99).

Cách chạy độc lập:
    python scripts/load_test.py --ws 500 --http 500
"""

import argparse
import asyncio
from decimal import Decimal
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx
from sqlalchemy import BigInteger, String, create_engine, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.model.customer import CartItem, Voucher  # noqa: F401
from app.model.database import Base, SessionLocal, get_db
from app.model.entities import (
    Driver,
    FoodItem,
    Menu,
    Order,
    Restaurant,
    User,
    UserRole,
    UserStatus,
    Wallet,
    WalletOwner,
)
from app.model.operations import (
    AuditLog,
    DriverLocationLog,
    DriverOffer,
    FeeSettings,
    LoginAttempt,
    OrderReview,
    RevokedToken,
    SystemConfig,
    UploadedFile,
)  # noqa: F401
from app.services.auth import hash_password, issue_token
from mainsever import app


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(
        len(sorted_values) - 1,
        max(0, math.ceil((pct / 100.0) * len(sorted_values)) - 1),
    )
    return round(sorted_values[idx], 2)


def _setup_fast_sqlite_context():
    """Khởi tạo SQLite in-memory phục vụ Load Test độc lập khi chưa chạy PostgreSQL."""

    @compiles(JSONB, "sqlite")
    def _compile_jsonb_sqlite(_element, _compiler, **_kw):
        return "JSON"

    @compiles(BigInteger, "sqlite")
    def _compile_bigint_sqlite(_element, _compiler, **_kw):
        return "INTEGER"

    if not os.getenv("AUTH_SECRET") or len(os.getenv("AUTH_SECRET", "")) < 32:
        os.environ["AUTH_SECRET"] = "load-test-benchmark-secret-key-at-least-32-chars"

    saved_cols = []
    for model_cls, col_name in (
        (Restaurant, "geom"),
        (Driver, "geom"),
        (Order, "delivery_geom"),
    ):
        col = model_cls.__table__.c[col_name]
        saved_cols.append((col, col.type, col.computed))
        col.type = String()
        col.computed = None

    tmpdir = tempfile.TemporaryDirectory()
    db_file = Path(tmpdir.name) / "loadtest.db"
    sqlite_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
    with sqlite_engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
    Base.metadata.create_all(bind=sqlite_engine)
    SessionTesting = sessionmaker(autocommit=False, autoflush=False, bind=sqlite_engine)

    with SessionTesting() as db:
        db.add(FeeSettings(id=1))
        owner = User(
            full_name="Merchant Load",
            email="merchant_load@labep.vn",
            phone="0900001111",
            password_hash=hash_password("Password123!"),
            role=UserRole.RESTAURANT_MANAGER,
            status=UserStatus.ACTIVE,
            is_verified=True,
        )
        customer = User(
            full_name="Customer Load",
            email="customer_load@labep.vn",
            phone="0900002222",
            password_hash=hash_password("Password123!"),
            role=UserRole.CUSTOMER,
            status=UserStatus.ACTIVE,
            is_verified=True,
        )
        db.add_all([owner, customer])
        db.flush()
        db.add(
            Wallet(
                user_id=customer.id,
                owner_type=WalletOwner.CUSTOMER,
                balance=Decimal("100000000.00"),
            )
        )
        rest = Restaurant(
            owner_id=owner.id,
            name="Bếp Nhà LoadTest",
            slug="bep-nha-loadtest",
            phone="0900001111",
            address="19 Nguyễn Hữu Thọ, Q7",
            latitude=Decimal("10.7326"),
            longitude=Decimal("106.6998"),
            is_active=True,
            is_open=True,
        )
        db.add(rest)
        db.flush()
        menu = Menu(restaurant_id=rest.id, name="Món chính", is_active=True)
        db.add(menu)
        db.flush()
        dish = FoodItem(
            restaurant_id=rest.id,
            menu_id=menu.id,
            name="Cơm Gà LoadTest",
            base_price=Decimal("55000.00"),
            is_available=True,
            is_active=True,
        )
        db.add(dish)
        db.commit()
        customer_id = customer.id
        dish_id = dish.id

    def override_get_db():
        with SessionTesting() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    import Routers.Restaurant as merchant_router

    old_merchant_session = merchant_router.SessionLocal
    merchant_router.SessionLocal = SessionTesting

    def cleanup():
        app.dependency_overrides.clear()
        merchant_router.SessionLocal = old_merchant_session
        for col, col_type, comp in saved_cols:
            col.type = col_type
            col.computed = comp
        sqlite_engine.dispose()
        tmpdir.cleanup()

    return issue_token(customer_id), dish_id, cleanup


async def _run_websocket_load_async(connections: int = 500) -> dict:
    """Mở đồng thời N kết nối WebSocket thật tới /ws/restaurant/orders qua ASGI và kiểm tra PING/PONG."""
    import Routers.Restaurant as merchant_router

    with merchant_router.SessionLocal() as db:
        merchant_id = db.scalar(
            select(User.id)
            .where(
                User.role == UserRole.RESTAURANT_MANAGER,
                User.status == UserStatus.ACTIVE,
            )
            .order_by(User.id)
            .limit(1)
        )
        merchant_token = issue_token(merchant_id)
    latencies_ms: list[float] = []
    errors: list[str] = []
    ready_barrier = asyncio.Barrier(connections)

    async def _single_ws(seq: int) -> None:
        in_q: asyncio.Queue = asyncio.Queue()
        out_q: asyncio.Queue = asyncio.Queue()
        scope = {
            "type": "websocket",
            "asgi": {"version": "3.0"},
            "scheme": "ws",
            "path": "/ws/restaurant/orders",
            "raw_path": b"/ws/restaurant/orders",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 50000 + (seq % 10000)),
            "server": ("testserver", 80),
        }
        start = time.perf_counter()
        await in_q.put({"type": "websocket.connect"})
        server_task = asyncio.create_task(app(scope, in_q.get, out_q.put))
        try:
            accept_msg = await asyncio.wait_for(out_q.get(), timeout=20)
            assert accept_msg["type"] == "websocket.accept"
            await in_q.put(
                {
                    "type": "websocket.receive",
                    "text": json.dumps({"token": merchant_token}),
                }
            )
            connected_msg = await asyncio.wait_for(out_q.get(), timeout=20)
            assert json.loads(connected_msg["text"])["event"] == "CONNECTED"

            await asyncio.wait_for(ready_barrier.wait(), timeout=25)

            await in_q.put(
                {
                    "type": "websocket.receive",
                    "text": json.dumps({"action": "PING", "client_ts": seq}),
                }
            )
            pong_msg = await asyncio.wait_for(out_q.get(), timeout=20)
            assert json.loads(pong_msg["text"])["event"] == "PONG"
            latencies_ms.append((time.perf_counter() - start) * 1000.0)
        except Exception as exc:
            errors.append(str(exc))
        finally:
            await in_q.put({"type": "websocket.disconnect", "code": 1000})
            try:
                await asyncio.wait_for(server_task, timeout=5)
            except Exception:
                server_task.cancel()

    t0 = time.perf_counter()
    await asyncio.gather(*[_single_ws(i) for i in range(connections)])
    elapsed = max(0.001, time.perf_counter() - t0)
    latencies_ms.sort()

    return {
        "target": "/ws/restaurant/orders",
        "total_connections": connections,
        "succeeded": len(latencies_ms),
        "failed": len(errors),
        "elapsed_seconds": round(elapsed, 3),
        "throughput_conn_per_sec": round(len(latencies_ms) / elapsed, 2),
        "p50_ms": _percentile(latencies_ms, 50),
        "p95_ms": _percentile(latencies_ms, 95),
        "p99_ms": _percentile(latencies_ms, 99),
        "max_ms": round(max(latencies_ms, default=0.0), 2),
        "sample_errors": errors[:5],
    }


async def _run_http_load_async(
    requests_count: int = 500,
    concurrency: int = 50,
    token: str | None = None,
    dish_id: int = 1,
    cart_toppings: list[dict] | None = None,
    clear_cart_after: bool = False,
) -> dict:
    """Mô phỏng N HTTP requests song song cho trang chủ, menu API và luồng đặt đơn."""
    latencies_ms: list[float] = []
    errors: list[str] = []
    sem = asyncio.Semaphore(concurrency)
    transport = httpx.ASGITransport(app=app)
    cart_write_limit = min(90, (requests_count + 2) // 3)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    cart_body = {"dish_id": dish_id, "quantity": 1}
    if cart_toppings:
        cart_body["selected_toppings"] = cart_toppings

    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:

        async def _single_http(seq: int) -> None:
            async with sem:
                start = time.perf_counter()
                try:
                    mode = seq % 3
                    if mode == 0:
                        resp = await client.get("/api/v1/customer/dishes/recommended")
                    elif mode == 1 or seq // 3 >= cart_write_limit:
                        resp = await client.get("/api/v1/customer/restaurants/featured")
                    else:
                        resp = await client.post(
                            "/api/v1/customer/cart/items",
                            headers=headers,
                            json=cart_body,
                        )
                    if resp.status_code not in (200, 201):
                        errors.append(f"HTTP {resp.status_code}: {resp.text[:120]}")
                        return
                    latencies_ms.append((time.perf_counter() - start) * 1000.0)
                except Exception as exc:
                    errors.append(str(exc))

        t0 = time.perf_counter()
        if clear_cart_after and token:
            await client.delete("/api/v1/customer/cart", headers=headers)
        await asyncio.gather(*[_single_http(i) for i in range(requests_count)])
        elapsed = max(0.001, time.perf_counter() - t0)
        if clear_cart_after and token:
            await client.delete("/api/v1/customer/cart", headers=headers)

    latencies_ms.sort()
    return {
        "target": "API catalog & cart/order endpoints",
        "total_requests": requests_count,
        "succeeded": len(latencies_ms),
        "failed": len(errors),
        "elapsed_seconds": round(elapsed, 3),
        "throughput_req_per_sec": round(len(latencies_ms) / elapsed, 2),
        "p50_ms": _percentile(latencies_ms, 50),
        "p95_ms": _percentile(latencies_ms, 95),
        "p99_ms": _percentile(latencies_ms, 99),
        "max_ms": round(max(latencies_ms, default=0.0), 2),
        "sample_errors": errors[:5],
    }


def _postgres_available() -> bool:
    try:
        from app.model.database import DATABASE_URL

        eng = create_engine(DATABASE_URL, connect_args={"connect_timeout": 1})
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        eng.dispose()
        return True
    except Exception:
        return False


def _discover_postgres_target() -> tuple[str, int, list[dict]]:
    """Tự động tìm khách hàng và món ăn khả dụng thực tế trong DB để test tải."""
    with SessionLocal() as db:
        customer_id = db.scalar(
            select(User.id)
            .where(User.role == UserRole.CUSTOMER, User.status == UserStatus.ACTIVE)
            .order_by(User.id)
            .limit(1)
        )
        dish = db.scalar(
            select(FoodItem)
            .join(Menu, Menu.id == FoodItem.menu_id)
            .join(Restaurant, Restaurant.id == FoodItem.restaurant_id)
            .where(
                FoodItem.is_active.is_(True),
                FoodItem.is_available.is_(True),
                Menu.is_active.is_(True),
                Restaurant.is_active.is_(True),
                Restaurant.is_open.is_(True),
            )
            .order_by(FoodItem.id)
            .limit(1)
        )
        if customer_id is None or dish is None:
            raise RuntimeError(
                "Không tìm thấy customer/food_item khả dụng trong PostgreSQL."
            )
        toppings: list[dict] = []
        for grp in (dish.options_schema or {}).get("groups", []):
            min_sel = grp.get("min_select", 1 if grp.get("required") else 0)
            for opt in grp.get("options", [])[:min_sel]:
                toppings.append({"group": grp["name"], "option": opt["title"]})
        return issue_token(int(customer_id)), int(dish.id), toppings


async def run_load_benchmark_async(
    ws_connections: int = 500, http_requests: int = 500, concurrency: int = 50
) -> dict:
    cleanup = None
    token = None
    dish_id = 1
    cart_toppings = None
    pg_ready = _postgres_available()
    prev_secret = os.environ.get("AUTH_SECRET")
    if not prev_secret or len(prev_secret) < 32:
        os.environ["AUTH_SECRET"] = "load-test-benchmark-secret-key-at-least-32-chars"
    if not pg_ready:
        token, dish_id, cleanup = _setup_fast_sqlite_context()
    else:
        token, dish_id, cart_toppings = _discover_postgres_target()
        concurrency = min(concurrency, 10)
    try:
        ws_report = await _run_websocket_load_async(connections=ws_connections)
        http_report = await _run_http_load_async(
            requests_count=http_requests,
            concurrency=concurrency,
            token=token,
            dish_id=dish_id,
            cart_toppings=cart_toppings,
            clear_cart_after=pg_ready,
        )
        return {"websocket": ws_report, "http": http_report}
    finally:
        if cleanup:
            cleanup()
        if prev_secret is None:
            os.environ.pop("AUTH_SECRET", None)
        else:
            os.environ["AUTH_SECRET"] = prev_secret


def run_load_benchmark(
    ws_connections: int = 500, http_requests: int = 500, concurrency: int = 50
) -> dict:
    return asyncio.run(
        run_load_benchmark_async(
            ws_connections=ws_connections,
            http_requests=http_requests,
            concurrency=concurrency,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Multi-Restaurant Load Testing Benchmark"
    )
    parser.add_argument(
        "--ws",
        type=int,
        default=500,
        help="Số kết nối WebSocket đồng thời (mặc định 500)",
    )
    parser.add_argument(
        "--http", type=int, default=500, help="Số HTTP requests mô phỏng (mặc định 500)"
    )
    parser.add_argument(
        "--concurrency", type=int, default=50, help="Số worker song song cho HTTP"
    )
    args = parser.parse_args()

    results = run_load_benchmark(
        ws_connections=args.ws, http_requests=args.http, concurrency=args.concurrency
    )
    print("=== KẾT QUẢ LOAD TEST (STT 42 & STT 45) ===")
    print("WebSocket:", results["websocket"])
    print("HTTP API :", results["http"])
