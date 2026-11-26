"""External-provider fixtures for browser tests, never used by the application by default."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit, parse_qs
from math import hypot


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path)
        q = parse_qs(path.query)
        if path.path.startswith("/route/"):
            points = path.path.rstrip("/").split("/")[-1].split(";")
            a, b = [list(map(float, x.split(","))) for x in points]
            coords = [a, [(a[0] + b[0]) / 2 + 0.001, (a[1] + b[1]) / 2], b]
            data = {
                "code": "Ok",
                "routes": [
                    {
                        "distance": max(50, hypot(a[0] - b[0], a[1] - b[1]) * 111000),
                        "duration": 900,
                        "geometry": {"coordinates": coords},
                    }
                ],
            }
        else:
            far = "10" in q.get("q", [""])[0]
            lat = (
                float(q.get("lat", [10.868921 if far else 10.778921])[0])
                if path.path.startswith("/reverse")
                else (10.868921 if far else 10.778921)
            )
            lon = (
                float(q.get("lon", [106.691405])[0])
                if path.path.startswith("/reverse")
                else 106.691405
            )
            data = {
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [lon, lat]},
                        "properties": {
                            "name": (
                                "Điểm giao thử 10 km"
                                if far or lat > 10.85
                                else "Địa chỉ thử gần quán"
                            ),
                            "street": "Đường kiểm thử",
                            "city": "TP Hồ Chí Minh",
                            "country": "Việt Nam",
                        },
                    }
                ]
            }
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8872), Handler).serve_forever()
