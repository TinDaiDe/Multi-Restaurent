"""STT 42 & STT 45: Kiểm thử tải hệ thống (Load Testing) — 500 kết nối WebSocket & API đồng thời.

Đo lường thực tế:
1. Mô phỏng 500 kết nối WebSocket đồng thời gửi/nhận sự kiện thời gian thực (kiểm chứng NFR-08 <= 2000ms).
2. Mô phỏng 500 yêu cầu HTTP API đồng thời đặt/xử lý đơn & truy vấn doanh thu (kiểm chứng NFR-05 P95 < 500ms).
3. Xuất báo cáo số liệu chi tiết ra console và file `load_test_results.json`.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import sys
import time
from typing import Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import httpx  # noqa: E402
import mainsever  # noqa: E402


def compute_percentiles(latencies_ms: List[float]) -> Dict[str, float]:
    """Tính toán các phân vị độ trễ Min, Mean, P50, P95, P99, Max (đơn vị ms)."""
    ordered = sorted(latencies_ms)
    n = len(ordered)
    if n == 0:
        return {"min": 0.0, "avg": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}

    def pct(p: float) -> float:
        idx = min(n - 1, max(0, int(round((p / 100.0) * (n - 1)))))
        return round(ordered[idx], 2)

    return {
        "min": round(ordered[0], 2),
        "avg": round(statistics.fmean(ordered), 2),
        "p50": pct(50),
        "p95": pct(95),
        "p99": pct(99),
        "max": round(ordered[-1], 2),
    }


async def run_single_ws_session(session_id: int) -> float:
    """Mô phỏng 1 phiên kết nối ASGI WebSocket trực tiếp đến `/ws/restaurant/orders`."""
    inbound_queue: asyncio.Queue = asyncio.Queue()
    outbound_queue: asyncio.Queue = asyncio.Queue()

    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "scheme": "ws",
        "path": "/ws/restaurant/orders",
        "raw_path": b"/ws/restaurant/orders",
        "query_string": b"",
        "headers": [(b"host", b"localhost")],
        "client": ("127.0.0.1", 50000 + session_id),
        "server": ("127.0.0.1", 8000),
        "subprotocols": [],
    }

    async def receive():
        return await inbound_queue.get()

    async def send(message):
        await outbound_queue.put(message)

    app_task = asyncio.create_task(mainsever.app(scope, receive, send))
    t0 = time.perf_counter()

    await inbound_queue.put({"type": "websocket.connect"})
    accept_msg = await outbound_queue.get()
    assert accept_msg["type"] == "websocket.accept"
    connected_msg = await outbound_queue.get()
    assert connected_msg["type"] == "websocket.send"

    # Gửi bản tin PING đo khứ hồi realtime
    await inbound_queue.put(
        {
            "type": "websocket.receive",
            "text": json.dumps({"action": "PING", "client_ts": t0}),
        }
    )
    pong_msg = await outbound_queue.get()
    assert "PONG" in pong_msg.get("text", "")
    rtt_ms = (time.perf_counter() - t0) * 1000.0

    await inbound_queue.put({"type": "websocket.disconnect", "code": 1000})
    await app_task
    return rtt_ms


async def benchmark_500_websockets(concurrency: int = 500) -> Dict[str, object]:
    """Chạy đồng thời 500 kết nối WebSocket tới Server."""
    start = time.perf_counter()
    results = await asyncio.gather(*(run_single_ws_session(i) for i in range(concurrency)), return_exceptions=True)
    wall_s = time.perf_counter() - start

    latencies = [r for r in results if isinstance(r, (int, float))]
    failures = len(results) - len(latencies)
    stats = compute_percentiles(latencies)
    return {
        "target_connections": concurrency,
        "successful_connections": len(latencies),
        "failed_connections": failures,
        "success_rate_pct": round(len(latencies) * 100.0 / concurrency, 2),
        "total_duration_s": round(wall_s, 3),
        "throughput_conn_per_s": round(concurrency / max(wall_s, 0.001), 1),
        "latency_ms": stats,
        "nfr_08_pass": stats["p95"] <= 2000.0 and failures == 0,
    }


async def benchmark_500_http_orders(total_requests: int = 500) -> Dict[str, object]:
    """Chạy đồng thời 500 request HTTP đặt/mô phỏng đơn & truy vấn API qua AsyncClient."""
    transport = httpx.ASGITransport(app=mainsever.app)
    latencies: List[float] = []
    failures = 0

    async with httpx.AsyncClient(transport=transport, base_url="http://loadtest.local") as client:
        async def single_request(idx: int):
            nonlocal failures
            t0 = time.perf_counter()
            if idx % 2 == 0:
                resp = await client.post(
                    "/api/restaurant/orders/simulate",
                    json={
                        "order_code": f"ORD-LOAD-{idx:04d}",
                        "items_summary": "1x Cơm gà nướng mật ong",
                        "payment_label": "Đã trả VNPay",
                        "total_amount": 85000,
                        "note": "Load Test 500 Users",
                    },
                )
            else:
                resp = await client.get("/api/restaurant/revenue-summary?date_filter=2026-11-06&shift=all")
            elapsed = (time.perf_counter() - t0) * 1000.0
            if resp.status_code == 200:
                latencies.append(elapsed)
            else:
                failures += 1

        start = time.perf_counter()
        await asyncio.gather(*(single_request(i) for i in range(total_requests)))
        wall_s = time.perf_counter() - start

    stats = compute_percentiles(latencies)
    return {
        "total_requests": total_requests,
        "successful_requests": len(latencies),
        "failed_requests": failures,
        "success_rate_pct": round(len(latencies) * 100.0 / total_requests, 2),
        "total_duration_s": round(wall_s, 3),
        "throughput_req_per_s": round(total_requests / max(wall_s, 0.001), 1),
        "latency_ms": stats,
        "nfr_05_pass": stats["p95"] < 500.0 and failures == 0,
    }


async def main() -> Dict[str, object]:
    print("=" * 68)
    print(" BẮT ĐẦU KIỂM THỬ TẢI HỆ THỐNG (LOAD TESTING - 500 CONCURRENT USERS)")
    print("=" * 68)

    ws_report = await benchmark_500_websockets(500)
    http_report = await benchmark_500_http_orders(500)

    summary = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "websocket_500_concurrent": ws_report,
        "http_api_500_concurrent": http_report,
    }

    out_file = Path(__file__).resolve().parent / "load_test_results.json"
    out_file.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[1] WebSocket 500 kết nối đồng thời:")
    print(f"    - Thành công: {ws_report['successful_connections']}/500 ({ws_report['success_rate_pct']}%)")
    print(f"    - Độ trễ (ms): Avg={ws_report['latency_ms']['avg']} | P50={ws_report['latency_ms']['p50']} | P95={ws_report['latency_ms']['p95']} | Max={ws_report['latency_ms']['max']}")
    print(f"    - Đánh giá NFR-08 (<= 2000ms): {'ĐẠT (PASS)' if ws_report['nfr_08_pass'] else 'KHÔNG ĐẠT'}")

    print(f"\n[2] HTTP Order & Revenue API 500 requests đồng thời:")
    print(f"    - Thành công: {http_report['successful_requests']}/500 ({http_report['success_rate_pct']}%)")
    print(f"    - Thông lượng: {http_report['throughput_req_per_s']} req/s")
    print(f"    - Độ trễ (ms): Avg={http_report['latency_ms']['avg']} | P50={http_report['latency_ms']['p50']} | P95={http_report['latency_ms']['p95']} | Max={http_report['latency_ms']['max']}")
    print(f"    - Đánh giá NFR-05 (P95 < 500ms): {'ĐẠT (PASS)' if http_report['nfr_05_pass'] else 'KHÔNG ĐẠT'}")
    print(f"\n>> Đã xuất kết quả chi tiết ra: {out_file}")
    return summary


if __name__ == "__main__":
    asyncio.run(main())
