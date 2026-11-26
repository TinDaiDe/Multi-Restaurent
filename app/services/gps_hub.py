"""Thread-safe realtime WebSocket pub/sub hub for Driver GPS, Order Tracking & Admin Map."""
import asyncio
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

_order_waiters: dict[int, set[tuple[asyncio.AbstractEventLoop, asyncio.Event]]] = defaultdict(set)
_driver_sockets: dict[int, set[tuple[asyncio.AbstractEventLoop, WebSocket]]] = defaultdict(set)
_admin_sockets: set[tuple[asyncio.AbstractEventLoop, WebSocket]] = set()


def subscribe_order(order_id: int) -> tuple[asyncio.AbstractEventLoop, asyncio.Event]:
    """Register an asyncio.Event that wakes immediately when order state or driver GPS changes."""
    loop = asyncio.get_running_loop()
    entry = (loop, asyncio.Event())
    _order_waiters[int(order_id)].add(entry)
    return entry


def unsubscribe_order(order_id: int, entry: tuple[asyncio.AbstractEventLoop, asyncio.Event]) -> None:
    waiters = _order_waiters.get(int(order_id))
    if not waiters:
        return
    waiters.discard(entry)
    if not waiters:
        _order_waiters.pop(int(order_id), None)


def notify_order(order_id: int | None) -> None:
    """Wake all WebSocket tracking subscribers for an order (safe from sync or async context)."""
    if not order_id:
        return
    waiters = list(_order_waiters.get(int(order_id), ()))
    for loop, ev in waiters:
        try:
            if not loop.is_closed():
                loop.call_soon_threadsafe(ev.set)
        except RuntimeError:
            pass


def register_driver(driver_id: int, ws: WebSocket) -> tuple[asyncio.AbstractEventLoop, WebSocket]:
    loop = asyncio.get_running_loop()
    entry = (loop, ws)
    _driver_sockets[int(driver_id)].add(entry)
    return entry


def unregister_driver(driver_id: int, entry: tuple[asyncio.AbstractEventLoop, WebSocket]) -> None:
    sockets = _driver_sockets.get(int(driver_id))
    if not sockets:
        return
    sockets.discard(entry)
    if not sockets:
        _driver_sockets.pop(int(driver_id), None)


async def push_to_driver(driver_id: int, payload: dict[str, Any]) -> None:
    sockets = list(_driver_sockets.get(int(driver_id), ()))
    for entry in sockets:
        _, ws = entry
        try:
            await ws.send_json(payload)
        except Exception:
            unregister_driver(driver_id, entry)


def push_to_driver_sync(driver_id: int, payload: dict[str, Any]) -> None:
    sockets = list(_driver_sockets.get(int(driver_id), ()))
    for entry in sockets:
        loop, _ = entry
        try:
            if not loop.is_closed():
                asyncio.run_coroutine_threadsafe(push_to_driver(driver_id, payload), loop)
        except RuntimeError:
            pass


def register_admin(ws: WebSocket) -> tuple[asyncio.AbstractEventLoop, WebSocket]:
    loop = asyncio.get_running_loop()
    entry = (loop, ws)
    _admin_sockets.add(entry)
    return entry


def unregister_admin(entry: tuple[asyncio.AbstractEventLoop, WebSocket]) -> None:
    _admin_sockets.discard(entry)


async def broadcast_admin(payload: dict[str, Any]) -> None:
    for entry in list(_admin_sockets):
        _, ws = entry
        try:
            await ws.send_json(payload)
        except Exception:
            unregister_admin(entry)


def broadcast_admin_sync(payload: dict[str, Any]) -> None:
    loops = {loop for loop, _ in list(_admin_sockets) if not loop.is_closed()}
    for loop in loops:
        try:
            asyncio.run_coroutine_threadsafe(broadcast_admin(payload), loop)
        except RuntimeError:
            pass
