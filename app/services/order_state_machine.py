"""Compatibility service for the existing in-memory merchant demo router.

Persistent customer orders use app.model.entities.Order; this aggregate is only
used by the pre-existing merchant UI simulation.
"""
from dataclasses import dataclass
from enum import Enum
from app.model.entities import OrderStatus


class ActorRole(str, Enum):
    RESTAURANT_MANAGER = "RESTAURANT_MANAGER"


class InvalidOrderTransitionError(ValueError):
    pass


class OrderValidationError(ValueError):
    pass


@dataclass
class OrderAggregate:
    order_code: str
    customer_id: int
    restaurant_id: int
    total_amount: float
    status: OrderStatus = OrderStatus.PENDING_CONFIRMATION
    driver_id: int | None = None
    reject_or_cancel_reason: str | None = None


class OrderStateMachine:
    ALLOWED = {
        OrderStatus.PENDING_CONFIRMATION: {OrderStatus.CONFIRMED, OrderStatus.PREPARING, OrderStatus.REJECTED, OrderStatus.CANCELLED},
        OrderStatus.CONFIRMED: {OrderStatus.PREPARING, OrderStatus.CANCELLED},
        OrderStatus.PREPARING: {OrderStatus.READY_FOR_PICKUP},
        OrderStatus.READY_FOR_PICKUP: {OrderStatus.WAITING_FOR_DRIVER},
    }

    @classmethod
    def transition(cls, order, target_status, actor_role, reason=None):
        target = OrderStatus(target_status)
        if actor_role != ActorRole.RESTAURANT_MANAGER:
            raise OrderValidationError("Không có quyền cập nhật.")
        if target not in cls.ALLOWED.get(order.status, set()):
            raise InvalidOrderTransitionError(f"Không thể chuyển {order.status.value} sang {target.value}.")
        if target in {OrderStatus.REJECTED, OrderStatus.CANCELLED} and not (reason and reason.strip()):
            raise OrderValidationError("Cần lý do hủy/từ chối đơn.")
        order.status = target
        order.reject_or_cancel_reason = reason
