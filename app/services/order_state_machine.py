"""Máy trạng thái vòng đời đơn hàng (Order Lifecycle State Machine).

Đáp ứng yêu cầu chức năng & phi chức năng:
- FR-08, FR-09: Nhà hàng tiếp nhận / từ chối đơn (kèm lý do) và cập nhật chế biến.
- FR-15, FR-16, FR-17: Tài xế nhận chuyến, lấy món, giao hàng và hoàn tất đơn.
- FR-21: Quản trị viên can thiệp xử lý đơn treo (WaitingForDriver / Hủy hoàn tiền).
- NFR-04: Đảm bảo tính nhất quán tuyệt đối, không nhảy cóc trạng thái sai quy tắc.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional, Set


class OrderStatus(str, Enum):
    """Tập trạng thái chuẩn của đơn hàng trong toàn hệ thống."""

    PENDING_CONFIRMATION = "PENDING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    PREPARING = "PREPARING"
    READY_FOR_PICKUP = "READY_FOR_PICKUP"
    WAITING_FOR_DRIVER = "WAITING_FOR_DRIVER"
    PICKED_UP = "PICKED_UP"
    DELIVERING = "DELIVERING"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class ActorRole(str, Enum):
    """Vai trò tác nhân thực hiện chuyển trạng thái (RBAC)."""

    CUSTOMER = "CUSTOMER"
    RESTAURANT_MANAGER = "RESTAURANT_MANAGER"
    DRIVER = "DRIVER"
    ADMIN = "ADMIN"
    SYSTEM = "SYSTEM"


class InvalidOrderTransitionError(ValueError):
    """Ngoại lệ khi chuyển trạng thái không hợp lệ hoặc nhảy cóc giai đoạn."""


class OrderValidationError(ValueError):
    """Ngoại lệ khi thiếu điều kiện nghiệp vụ (thiếu lý do từ chối, thiếu tài xế, sai quyền)."""


TERMINAL_STATUSES: Set[OrderStatus] = {
    OrderStatus.COMPLETED,
    OrderStatus.REJECTED,
    OrderStatus.CANCELLED,
}

# Đồ thị chuyển trạng thái hợp lệ (Directed State Graph)
ALLOWED_TRANSITIONS: Dict[OrderStatus, Set[OrderStatus]] = {
    OrderStatus.PENDING_CONFIRMATION: {
        OrderStatus.CONFIRMED,
        OrderStatus.PREPARING,
        OrderStatus.REJECTED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.CONFIRMED: {
        OrderStatus.PREPARING,
        OrderStatus.WAITING_FOR_DRIVER,
        OrderStatus.CANCELLED,
    },
    OrderStatus.PREPARING: {
        OrderStatus.READY_FOR_PICKUP,
        OrderStatus.WAITING_FOR_DRIVER,
        OrderStatus.CANCELLED,
    },
    OrderStatus.WAITING_FOR_DRIVER: {
        OrderStatus.READY_FOR_PICKUP,
        OrderStatus.PICKED_UP,
        OrderStatus.CANCELLED,
    },
    OrderStatus.READY_FOR_PICKUP: {
        OrderStatus.WAITING_FOR_DRIVER,
        OrderStatus.PICKED_UP,
        OrderStatus.CANCELLED,
    },
    OrderStatus.PICKED_UP: {
        OrderStatus.DELIVERING,
    },
    OrderStatus.DELIVERING: {
        OrderStatus.COMPLETED,
    },
    OrderStatus.COMPLETED: set(),
    OrderStatus.REJECTED: set(),
    OrderStatus.CANCELLED: set(),
}

# Quyền chuyển trạng thái theo từng vai trò (RBAC Enforcement)
ROLE_PERMISSIONS: Dict[OrderStatus, Set[ActorRole]] = {
    OrderStatus.CONFIRMED: {ActorRole.RESTAURANT_MANAGER, ActorRole.ADMIN},
    OrderStatus.PREPARING: {ActorRole.RESTAURANT_MANAGER, ActorRole.ADMIN},
    OrderStatus.READY_FOR_PICKUP: {ActorRole.RESTAURANT_MANAGER, ActorRole.ADMIN},
    OrderStatus.WAITING_FOR_DRIVER: {ActorRole.SYSTEM, ActorRole.RESTAURANT_MANAGER, ActorRole.ADMIN},
    OrderStatus.REJECTED: {ActorRole.RESTAURANT_MANAGER, ActorRole.ADMIN},
    OrderStatus.PICKED_UP: {ActorRole.DRIVER, ActorRole.ADMIN},
    OrderStatus.DELIVERING: {ActorRole.DRIVER, ActorRole.ADMIN},
    OrderStatus.COMPLETED: {ActorRole.DRIVER, ActorRole.ADMIN},
    OrderStatus.CANCELLED: {ActorRole.CUSTOMER, ActorRole.ADMIN, ActorRole.SYSTEM},
}


@dataclass
class StateTransitionLog:
    """Bản ghi kiểm toán lịch sử chuyển trạng thái (FR-24)."""

    from_status: OrderStatus
    to_status: OrderStatus
    actor_role: ActorRole
    reason: Optional[str]
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class OrderAggregate:
    """Thực thể nghiệp vụ đơn hàng gắn kèm State Machine."""

    order_code: str
    customer_id: int
    restaurant_id: int
    total_amount: float
    status: OrderStatus = OrderStatus.PENDING_CONFIRMATION
    driver_id: Optional[int] = None
    reject_or_cancel_reason: Optional[str] = None
    history: List[StateTransitionLog] = field(default_factory=list)

    def assign_driver(self, driver_id: int, actor_role: ActorRole = ActorRole.SYSTEM) -> None:
        """Gán tài xế hợp lệ cho đơn hàng trước khi lấy món."""
        if self.status in TERMINAL_STATUSES:
            raise InvalidOrderTransitionError(
                f"Không thể gán tài xế cho đơn {self.order_code} đã kết thúc ({self.status.value})."
            )
        if driver_id <= 0:
            raise OrderValidationError("driver_id phải là số nguyên dương hợp lệ.")
        if actor_role not in {ActorRole.SYSTEM, ActorRole.DRIVER, ActorRole.ADMIN}:
            raise OrderValidationError(f"Vai trò {actor_role.value} không có quyền gán tài xế.")
        self.driver_id = driver_id


class OrderStateMachine:
    """Bộ điều khiển kiểm chứng và thực thi chuyển trạng thái đơn hàng."""

    @staticmethod
    def can_transition(current_status: OrderStatus, target_status: OrderStatus) -> bool:
        """Kiểm tra nhanh cạnh chuyển đổi có nằm trong đồ thị hợp lệ hay không."""
        return target_status in ALLOWED_TRANSITIONS.get(current_status, set())

    @classmethod
    def transition(
        cls,
        order: OrderAggregate,
        target_status: OrderStatus | str,
        actor_role: ActorRole | str,
        reason: Optional[str] = None,
    ) -> OrderAggregate:
        """Thực thi chuyển trạng thái kèm kiểm tra điều kiện tiên quyết & phân quyền RBAC."""
        target = OrderStatus(target_status) if isinstance(target_status, str) else target_status
        role = ActorRole(actor_role) if isinstance(actor_role, str) else actor_role
        current = order.status

        # 1. Chặn chuyển đổi từ trạng thái kết thúc
        if current in TERMINAL_STATUSES:
            raise InvalidOrderTransitionError(
                f"Đơn {order.order_code} đang ở trạng thái kết thúc '{current.value}', không thể chuyển sang '{target.value}'."
            )

        # 2. Chặn nhảy cóc hoặc chuyển ngược trạng thái
        if not cls.can_transition(current, target):
            raise InvalidOrderTransitionError(
                f"Chuyển trạng thái không hợp lệ cho đơn {order.order_code}: '{current.value}' -> '{target.value}'."
            )

        # 3. Kiểm tra phân quyền RBAC theo trạng thái đích
        allowed_roles = ROLE_PERMISSIONS.get(target, set())
        if role not in allowed_roles:
            raise OrderValidationError(
                f"Vai trò '{role.value}' không được phép chuyển đơn sang '{target.value}'."
            )

        # 4. Khách hàng chỉ được hủy đơn khi quán chưa xác nhận / chế biến
        if target == OrderStatus.CANCELLED and role == ActorRole.CUSTOMER:
            if current != OrderStatus.PENDING_CONFIRMATION:
                raise InvalidOrderTransitionError(
                    "Khách hàng chỉ có thể tự hủy đơn khi đang ở trạng thái PENDING_CONFIRMATION."
                )

        # 5. Bắt buộc nhập lý do khi Từ chối (FR-08) hoặc Hủy can thiệp (FR-21)
        if target in {OrderStatus.REJECTED, OrderStatus.CANCELLED}:
            cleaned_reason = (reason or "").strip()
            if not cleaned_reason:
                raise OrderValidationError(
                    f"Bắt buộc cung cấp lý do cụ thể khi chuyển sang trạng thái '{target.value}'."
                )
            order.reject_or_cancel_reason = cleaned_reason

        # 6. Bắt buộc đã có tài xế nhận chuyến trước khi lấy hàng / giao hàng / hoàn tất
        if target in {OrderStatus.PICKED_UP, OrderStatus.DELIVERING, OrderStatus.COMPLETED}:
            if order.driver_id is None:
                raise OrderValidationError(
                    f"Đơn {order.order_code} chưa được gán tài xế (driver_id=None), không thể chuyển sang '{target.value}'."
                )

        # 7. Ghi nhận trạng thái mới và nhật ký kiểm toán
        order.status = target
        order.history.append(
            StateTransitionLog(
                from_status=current,
                to_status=target,
                actor_role=role,
                reason=order.reject_or_cancel_reason if target in {OrderStatus.REJECTED, OrderStatus.CANCELLED} else reason,
            )
        )
        return order
