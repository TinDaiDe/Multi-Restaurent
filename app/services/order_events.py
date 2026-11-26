"""Order notifications after a successful database commit."""

from app.services import gps_hub


class OrderEvents:
    @staticmethod
    def cancelled(order, event):
        from Routers.Restaurant import ws_manager

        payload = {
            "event": "ORDER_UPDATED",
            "order_id": order.id,
            "restaurant_id": order.restaurant_id,
            "status": order.status.value,
            "order_code": order.order_code,
        }
        gps_hub.notify_order(order.id)
        if order.driver_id:
            gps_hub.push_to_driver_sync(
                order.driver_id, {**payload, "event": "TRIP_UPDATED", "trip": None}
            )
        ws_manager.broadcast_sync(payload)
        gps_hub.broadcast_admin_sync({**payload, "event": event})
