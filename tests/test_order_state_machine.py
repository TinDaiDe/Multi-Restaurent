"""STT 39: Kiểm thử tích hợp (Integration & Unit Tests) cho Máy trạng thái đơn hàng.

Kiểm chứng:
1. Luồng chuyển trạng thái hợp lệ đầy đủ từ lúc đặt đơn đến khi hoàn tất (Happy Path).
2. Chặn tuyệt đối các bước nhảy cóc trạng thái sai quy tắc (NFR-04).
3. Tính bất biến của các trạng thái kết thúc (COMPLETED, REJECTED, CANCELLED).
4. Ràng buộc lý do khi Nhà hàng từ chối (FR-08) và Admin can thiệp hủy đơn treo (FR-21).
5. Phân quyền RBAC và kiểm tra gán tài xế trước khi lấy hàng / giao hàng.
6. Tích hợp trực tiếp với endpoint FastAPI `/api/restaurant/orders/{code}/transition`.
"""
import pytest

from app.services.order_state_machine import (
    ActorRole,
    InvalidOrderTransitionError,
    OrderAggregate,
    OrderStateMachine,
    OrderStatus,
    OrderValidationError,
)


def test_happy_path_full_order_lifecycle():
    """Kiểm thử luồng chuẩn: Pending -> Confirmed -> Preparing -> Ready -> PickedUp -> Delivering -> Completed."""
    order = OrderAggregate(order_code="ORD-TC-001", customer_id=4, restaurant_id=1, total_amount=185000)
    assert order.status == OrderStatus.PENDING_CONFIRMATION

    OrderStateMachine.transition(order, OrderStatus.CONFIRMED, ActorRole.RESTAURANT_MANAGER)
    assert order.status == OrderStatus.CONFIRMED

    OrderStateMachine.transition(order, OrderStatus.PREPARING, ActorRole.RESTAURANT_MANAGER)
    assert order.status == OrderStatus.PREPARING

    # Hệ thống Dispatch gán tài xế thành công trong lúc quán đang nấu
    order.assign_driver(driver_id=1, actor_role=ActorRole.SYSTEM)
    assert order.driver_id == 1

    OrderStateMachine.transition(order, OrderStatus.READY_FOR_PICKUP, ActorRole.RESTAURANT_MANAGER)
    assert order.status == OrderStatus.READY_FOR_PICKUP

    OrderStateMachine.transition(order, OrderStatus.PICKED_UP, ActorRole.DRIVER)
    assert order.status == OrderStatus.PICKED_UP

    OrderStateMachine.transition(order, OrderStatus.DELIVERING, ActorRole.DRIVER)
    assert order.status == OrderStatus.DELIVERING

    OrderStateMachine.transition(order, OrderStatus.COMPLETED, ActorRole.DRIVER)
    assert order.status == OrderStatus.COMPLETED
    assert len(order.history) == 6
    assert [h.to_status for h in order.history] == [
        OrderStatus.CONFIRMED,
        OrderStatus.PREPARING,
        OrderStatus.READY_FOR_PICKUP,
        OrderStatus.PICKED_UP,
        OrderStatus.DELIVERING,
        OrderStatus.COMPLETED,
    ]


@pytest.mark.parametrize(
    "initial_status,illegal_target,role",
    [
        (OrderStatus.PENDING_CONFIRMATION, OrderStatus.READY_FOR_PICKUP, ActorRole.RESTAURANT_MANAGER),
        (OrderStatus.PENDING_CONFIRMATION, OrderStatus.PICKED_UP, ActorRole.DRIVER),
        (OrderStatus.PENDING_CONFIRMATION, OrderStatus.DELIVERING, ActorRole.DRIVER),
        (OrderStatus.PENDING_CONFIRMATION, OrderStatus.COMPLETED, ActorRole.ADMIN),
        (OrderStatus.PREPARING, OrderStatus.DELIVERING, ActorRole.DRIVER),
        (OrderStatus.PREPARING, OrderStatus.COMPLETED, ActorRole.DRIVER),
        (OrderStatus.READY_FOR_PICKUP, OrderStatus.COMPLETED, ActorRole.DRIVER),
        (OrderStatus.DELIVERING, OrderStatus.PREPARING, ActorRole.RESTAURANT_MANAGER),
    ],
)
def test_block_illegal_state_jumps(initial_status, illegal_target, role):
    """Đảm bảo không cho phép nhảy cóc hoặc đi lùi trạng thái đơn hàng."""
    order = OrderAggregate(
        order_code="ORD-TC-002",
        customer_id=4,
        restaurant_id=1,
        total_amount=120000,
        status=initial_status,
        driver_id=1,
    )
    with pytest.raises(InvalidOrderTransitionError):
        OrderStateMachine.transition(order, illegal_target, role, reason="Test illegal jump")


@pytest.mark.parametrize("terminal_status", [OrderStatus.COMPLETED, OrderStatus.REJECTED, OrderStatus.CANCELLED])
def test_terminal_states_are_immutable(terminal_status):
    """Đơn đã ở trạng thái kết thúc tuyệt đối không thể mở lại hoặc đổi trạng thái."""
    order = OrderAggregate(
        order_code="ORD-TC-003",
        customer_id=4,
        restaurant_id=1,
        total_amount=95000,
        status=terminal_status,
        driver_id=1,
    )
    with pytest.raises(InvalidOrderTransitionError):
        OrderStateMachine.transition(order, OrderStatus.PREPARING, ActorRole.ADMIN, reason="Reopen")


def test_restaurant_reject_requires_explicit_reason_and_pending_state():
    """FR-08: Nhà hàng từ chối đơn bắt buộc phải có lý do cụ thể và chỉ khi đang chờ xác nhận."""
    order = OrderAggregate(order_code="ORD-TC-004", customer_id=4, restaurant_id=1, total_amount=150000)

    # Từ chối rỗng lý do -> bị chặn
    with pytest.raises(OrderValidationError):
        OrderStateMachine.transition(order, OrderStatus.REJECTED, ActorRole.RESTAURANT_MANAGER, reason="   ")

    # Từ chối hợp lệ kèm lý do
    OrderStateMachine.transition(
        order,
        OrderStatus.REJECTED,
        ActorRole.RESTAURANT_MANAGER,
        reason="Món ăn vừa hết nguyên liệu đột xuất",
    )
    assert order.status == OrderStatus.REJECTED
    assert order.reject_or_cancel_reason == "Món ăn vừa hết nguyên liệu đột xuất"


def test_customer_cancel_boundary_vs_admin_intervention():
    """Khách chỉ hủy được khi quán chưa nấu; Admin có thể can thiệp hủy đơn treo WAITING_FOR_DRIVER (FR-21)."""
    order_customer = OrderAggregate(order_code="ORD-TC-005", customer_id=4, restaurant_id=1, total_amount=110000)
    OrderStateMachine.transition(order_customer, OrderStatus.PREPARING, ActorRole.RESTAURANT_MANAGER)

    # Khách hàng cố hủy khi bếp đang chế biến -> bị chặn
    with pytest.raises(InvalidOrderTransitionError):
        OrderStateMachine.transition(order_customer, OrderStatus.CANCELLED, ActorRole.CUSTOMER, reason="Đổi ý")

    # Đơn bị treo WAITING_FOR_DRIVER quá hạn -> Admin can thiệp hủy hoàn tiền thành công (FR-21)
    OrderStateMachine.transition(order_customer, OrderStatus.WAITING_FOR_DRIVER, ActorRole.SYSTEM)
    OrderStateMachine.transition(
        order_customer,
        OrderStatus.CANCELLED,
        ActorRole.ADMIN,
        reason="Không tìm được tài xế sau 10 phút, hoàn tiền VNPay tự động",
    )
    assert order_customer.status == OrderStatus.CANCELLED


def test_pickup_blocked_without_assigned_driver_and_rbac_violation():
    """Chặn tài xế lấy món khi đơn chưa gán driver_id và chặn sai vai trò RBAC."""
    order = OrderAggregate(
        order_code="ORD-TC-006",
        customer_id=4,
        restaurant_id=1,
        total_amount=140000,
        status=OrderStatus.READY_FOR_PICKUP,
        driver_id=None,
    )
    # Chưa gán driver_id
    with pytest.raises(OrderValidationError):
        OrderStateMachine.transition(order, OrderStatus.PICKED_UP, ActorRole.DRIVER)

    # Khách hàng giả mạo quyền chuyển sang PREPARING
    pending_order = OrderAggregate(order_code="ORD-TC-007", customer_id=4, restaurant_id=1, total_amount=99000)
    with pytest.raises(OrderValidationError):
        OrderStateMachine.transition(pending_order, OrderStatus.PREPARING, ActorRole.CUSTOMER)


def test_fastapi_restaurant_transition_integration(client):
    """Kiểm thử tích hợp HTTP API chuyển trạng thái đơn hàng của Nhà hàng."""
    sim_resp = client.post(
        "/api/restaurant/orders/simulate",
        json={"order_code": "ORD-API-901", "total_amount": 168000},
    )
    assert sim_resp.status_code == 200
    assert sim_resp.json()["ok"] is True

    # Chặn nhảy cóc từ PENDING sang READY_FOR_PICKUP qua API (HTTP 400)
    bad_resp = client.post(
        "/api/restaurant/orders/ORD-API-901/transition",
        json={"target_status": "READY_FOR_PICKUP"},
    )
    assert bad_resp.status_code == 400

    # Nhận & Chế biến hợp lệ (HTTP 200)
    ok_prep = client.post(
        "/api/restaurant/orders/ORD-API-901/transition",
        json={"target_status": "PREPARING"},
    )
    assert ok_prep.status_code == 200
    assert ok_prep.json()["status"] == "PREPARING"

    # Báo món sẵn sàng giao hợp lệ (HTTP 200)
    ok_ready = client.post(
        "/api/restaurant/orders/ORD-API-901/transition",
        json={"target_status": "READY_FOR_PICKUP"},
    )
    assert ok_ready.status_code == 200
    assert ok_ready.json()["status"] == "READY_FOR_PICKUP"
