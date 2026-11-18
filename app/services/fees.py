"""Shared pricing: customer quotes, checkout snapshots, admin configuration."""
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select

from app.model.operations import FeeSettings

LOCAL_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def get_fees(db, *, lock=False):
    stmt = select(FeeSettings).where(FeeSettings.id == 1)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    config = db.scalar(stmt)
    if config is None:
        raise HTTPException(503, "Chưa có cấu hình phí. Chạy migration --operations.")
    return config


def shipping_fee(config, distance=None, *, now=None):
    local_hour = (now or datetime.now(timezone.utc)).astimezone(LOCAL_ZONE).hour
    start, end = config.night_start_hour, config.night_end_hour
    is_night = (local_hour >= start or local_hour < end) if start > end else start <= local_hour < end
    extra_km = max(Decimal(0), Decimal(str(distance or 0)) - config.base_distance_km).to_integral_value(rounding=ROUND_CEILING)
    return money(config.base_fee + extra_km * config.per_km_fee + (config.night_surcharge if is_night else 0))


def fees_data(config):
    fields = ("base_fee", "base_distance_km", "per_km_fee", "night_surcharge", "restaurant_commission_rate", "driver_commission_rate")
    return {"version": config.version, **{key: float(getattr(config, key)) for key in fields},
            "night_start_hour": config.night_start_hour, "night_end_hour": config.night_end_hour,
            "timezone": "Asia/Ho_Chi_Minh", "currency": "VND", "distance_rounding": "ceil_extra_km",
            "updated_by": config.updated_by, "updated_at": config.updated_at.isoformat()}
