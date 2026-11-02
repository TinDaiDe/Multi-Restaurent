"""Preview Server cho toàn bộ 20 màn hình giao diện của 4 Actor (Customer, Restaurant, Driver, Admin).

Cách chạy:
    cd customer_templates
    python preview_app.py
hoặc:
    python -m uvicorn preview_app:app --reload --port 8000
"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import mimetypes
from pathlib import Path
import re
import sys
from urllib.parse import urlparse
from jinja2 import Environment, FileSystemLoader

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

jinja_env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)
jinja_env.globals["url_for"] = lambda endpoint, path="": f"/static/{path}"

ROUTES: list[tuple[re.Pattern[str], str]] = [
    # Actor 1: Customer (UC-01 -> UC-06, FR-01 -> FR-06)
    (re.compile(r"^/$"), "customer/home.html"),
    (re.compile(r"^/restaurant/(?P<restaurant_id>\d+)$"), "customer/restaurant_menu.html"),
    (re.compile(r"^/cart$"), "customer/cart.html"),
    (re.compile(r"^/checkout$"), "customer/checkout.html"),
    (re.compile(r"^/tracking/(?P<order_id>[^/]+)$"), "customer/tracking.html"),
    (re.compile(r"^/order-history$"), "customer/order_history.html"),
    (re.compile(r"^/profile$"), "customer/profile.html"),
    # Actor 2: Restaurant Manager (UC-07 -> UC-10, FR-07 -> FR-12)
    (re.compile(r"^/restaurant/orders$"), "restaurant/orders.html"),
    (re.compile(r"^/restaurant/menu$"), "restaurant/menu.html"),
    (re.compile(r"^/restaurant/store-info$"), "restaurant/store_info.html"),
    (re.compile(r"^/restaurant/revenue$"), "restaurant/revenue.html"),
    # Actor 3: Driver (UC-11 -> UC-15, FR-13 -> FR-18)
    (re.compile(r"^/driver/order-board$"), "driver/order_board.html"),
    (re.compile(r"^/driver/delivery-active$"), "driver/delivery_active.html"),
    (re.compile(r"^/driver/earnings$"), "driver/earnings.html"),
    # Actor 4: System Admin (UC-16 -> UC-19, FR-19 -> FR-24)
    (re.compile(r"^/admin/dashboard$"), "admin/dashboard.html"),
    (re.compile(r"^/admin/users$"), "admin/users.html"),
    (re.compile(r"^/admin/orders-monitor$"), "admin/orders_monitor.html"),
    (re.compile(r"^/admin/dispatch-monitor$"), "admin/dispatch_monitor.html"),
    (re.compile(r"^/admin/billing-config$"), "admin/billing_config.html"),
    (re.compile(r"^/admin/audit-logs$"), "admin/audit_logs.html"),
]


def resolve_request(path: str) -> tuple[int, str, bytes]:
    """Xử lý đường dẫn URL và trả về (status_code, content_type, body_bytes)."""
    clean_path = urlparse(path).path or "/"
    if clean_path != "/" and clean_path.endswith("/"):
        clean_path = clean_path.rstrip("/")

    if clean_path.startswith("/static/"):
        rel_path = clean_path.removeprefix("/static/")
        file_path = (STATIC_DIR / rel_path).resolve()
        if file_path.is_file() and str(file_path).startswith(str(STATIC_DIR.resolve())):
            mime_type, _ = mimetypes.guess_type(str(file_path))
            return 200, (mime_type or "application/octet-stream"), file_path.read_bytes()
        return 404, "text/plain; charset=utf-8", b"Not Found"

    for pattern, template_name in ROUTES:
        match = pattern.match(clean_path)
        if match:
            template = jinja_env.get_template(template_name)
            html = template.render(**match.groupdict())
            return 200, "text/html; charset=utf-8", html.encode("utf-8")

    return 404, "text/plain; charset=utf-8", f"404 Not Found: {clean_path}".encode("utf-8")


async def app(scope: dict, receive, send) -> None:
    """ASGI application tương thích trực tiếp với `python -m uvicorn preview_app:app`."""
    if scope["type"] != "http":
        return
    status, content_type, body = resolve_request(scope.get("path", "/"))
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", content_type.encode("latin-1"))],
        }
    )
    await send({"type": "http.response.body", "body": body})


class PreviewHTTPRequestHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler chuẩn không phụ thuộc thư viện ngoài."""

    def do_GET(self) -> None:
        status, content_type, body = resolve_request(self.path)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    host, port = "127.0.0.1", 8000
    print(f"Server giao diện Lá Bếp (4 Actor) đang chạy tại: http://{host}:{port}")
    print("- Customer:           http://127.0.0.1:8000/")
    print("- Restaurant Manager: http://127.0.0.1:8000/restaurant/orders")
    print("- Driver:             http://127.0.0.1:8000/driver/order-board")
    print("- System Admin:       http://127.0.0.1:8000/admin/dashboard")
    server = HTTPServer((host, port), PreviewHTTPRequestHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng server.")
