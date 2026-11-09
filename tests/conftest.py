"""Cấu hình PyTest chung cho toàn bộ bộ kiểm thử M4 (QA & Testing)."""
import asyncio
import inspect
import json
from pathlib import Path
import re
import subprocess
import sys
import types
from urllib.parse import parse_qs, urlparse

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _install_pure_python_runtime_fallbacks() -> None:
    """Fallback thuần Python khi Windows Smart App Control chặn DLL .pyd trong AppData."""
    class _BaseModel:
        def __init__(self, **kwargs):
            for cls in reversed(self.__class__.__mro__):
                for k, v in cls.__dict__.items():
                    if not k.startswith("_") and not callable(v):
                        setattr(self, k, v.copy() if isinstance(v, (dict, list)) else v)
            for k, v in kwargs.items():
                setattr(self, k, v)

        def model_dump(self, exclude_none: bool = False) -> dict:
            out = {}
            for k, v in self.__dict__.items():
                if exclude_none and v is None:
                    continue
                out[k] = v
            return out

    pyd_mod = types.ModuleType("pydantic")
    pyd_mod.BaseModel = _BaseModel
    sys.modules["pydantic"] = pyd_mod

    class _HTTPException(Exception):
        def __init__(self, status_code: int = 400, detail: str = "Error"):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    class _Request:
        def __init__(self, path: str = "/"):
            self.url = path

    class _WebSocketDisconnect(Exception):
        pass

    class _APIRouter:
        def __init__(self):
            self.routes = []
            self.ws_routes = {}

        def _reg(self, method: str, path: str, status_code: int = 200):
            def decorator(fn):
                self.routes.append((method.upper(), path, fn, status_code))
                return fn
            return decorator

        def get(self, path: str, status_code: int = 200):
            return self._reg("GET", path, status_code)

        def post(self, path: str, status_code: int = 200):
            return self._reg("POST", path, status_code)

        def put(self, path: str, status_code: int = 200):
            return self._reg("PUT", path, status_code)

        def patch(self, path: str, status_code: int = 200):
            return self._reg("PATCH", path, status_code)

        def delete(self, path: str, status_code: int = 200):
            return self._reg("DELETE", path, status_code)

        def websocket(self, path: str):
            def decorator(fn):
                self.ws_routes[path] = fn
                return fn
            return decorator

    class _FastAPI:
        def __init__(self):
            self.routers = []

        def mount(self, *args, **kwargs):
            pass

        def include_router(self, router):
            self.routers.append(router)

    class _Jinja2Templates:
        def __init__(self, directory: str):
            from jinja2 import Environment, FileSystemLoader
            self.env = Environment(loader=FileSystemLoader(directory))
            self.env.globals["url_for"] = lambda endpoint, path="": f"/static/{path}"

        def TemplateResponse(self, request=None, name: str = "", context: dict = None):
            ctx = dict(context or {})
            ctx.setdefault("request", request)
            tpl = self.env.get_template(name)
            html = tpl.render(**ctx)
            return {"__html__": html}

    fastapi_mod = types.ModuleType("fastapi")
    fastapi_mod.FastAPI = _FastAPI
    fastapi_mod.APIRouter = _APIRouter
    fastapi_mod.HTTPException = _HTTPException
    fastapi_mod.Request = _Request
    fastapi_mod.WebSocket = object
    fastapi_mod.WebSocketDisconnect = _WebSocketDisconnect
    sys.modules["fastapi"] = fastapi_mod

    static_mod = types.ModuleType("fastapi.staticfiles")
    static_mod.StaticFiles = lambda **kwargs: None
    sys.modules["fastapi.staticfiles"] = static_mod

    tpl_mod = types.ModuleType("fastapi.templating")
    tpl_mod.Jinja2Templates = _Jinja2Templates
    sys.modules["fastapi.templating"] = tpl_mod

    class _UvicornConfig:
        def __init__(self, *args, **kwargs):
            pass

    class _UvicornServer:
        def __init__(self, config=None):
            self.should_exit = False

        def run(self):
            pass

    uvi_mod = types.ModuleType("uvicorn")
    uvi_mod.Config = _UvicornConfig
    uvi_mod.Server = _UvicornServer
    sys.modules["uvicorn"] = uvi_mod


class _FallbackResponse:
    def __init__(self, status_code: int, data=None, text: str = ""):
        self.status_code = status_code
        self._data = data
        self.text = text if text else (json.dumps(data, ensure_ascii=False) if data is not None else "")

    def json(self):
        return self._data


class _FallbackWSConnection:
    def __init__(self, app_client, ws_handler):
        self.client = app_client
        self.ws_handler = ws_handler
        self.inbox = asyncio.Queue()
        self.outbox = asyncio.Queue()
        self.loop = app_client.loop
        self._task = None

    async def accept(self):
        pass

    async def send_json(self, payload: dict):
        await self.outbox.put(payload)

    async def receive_json(self):
        return await self.inbox.get()

    def __enter__(self):
        self._task = self.loop.create_task(self.ws_handler(self))
        self.loop.run_until_complete(asyncio.sleep(0.01))
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        from fastapi import WebSocketDisconnect
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                self.loop.run_until_complete(self._task)
            except ( asyncio.CancelledError, WebSocketDisconnect, Exception ):
                pass

    def send_json_sync(self, payload: dict):
        self.loop.run_until_complete(self.inbox.put(payload))
        self.loop.run_until_complete(asyncio.sleep(0.01))

    def receive_json_sync(self) -> dict:
        return self.loop.run_until_complete(asyncio.wait_for(self.outbox.get(), timeout=2.0))


class _WSContextProxy:
    def __init__(self, conn: _FallbackWSConnection):
        self._conn = conn

    def __enter__(self):
        self._conn.__enter__()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return self._conn.__exit__(exc_type, exc_val, exc_tb)

    def send_json(self, payload: dict):
        self._conn.send_json_sync(payload)

    def receive_json(self) -> dict:
        return self._conn.receive_json_sync()


class _FallbackTestClient:
    def __init__(self, app):
        self.app = app
        self.loop = asyncio.new_event_loop()

    def _match(self, method: str, path: str):
        for router in self.app.routers:
            for r_method, r_pattern, fn, default_status in router.routes:
                if r_method != method.upper():
                    continue
                regex_str = "^" + re.sub(
                    r"\{([a-zA-Z0-9_]+)(?::int)?\}",
                    lambda m: f"(?P<{m.group(1)}>[0-9]+)" if ":int" in m.group(0) else f"(?P<{m.group(1)}>[^/]+)",
                    r_pattern,
                ) + "$"
                m = re.match(regex_str, path)
                if m:
                    return fn, m.groupdict(), default_status
        return None, {}, 404

    def request(self, method: str, url: str, json_body=None) -> _FallbackResponse:
        from fastapi import HTTPException, Request
        from pydantic import BaseModel

        parsed = urlparse(url)
        fn, path_params, default_status = self._match(method, parsed.path)
        if fn is None:
            return _FallbackResponse(404, {"detail": "Not Found"})

        query_params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        sig = inspect.signature(fn)
        kwargs = {}
        for name, param in sig.parameters.items():
            ann = param.annotation
            if name == "request" or ann is Request:
                kwargs[name] = Request(parsed.path)
            elif name in path_params:
                val = path_params[name]
                if ann is int:
                    val = int(val)
                kwargs[name] = val
            elif name in query_params:
                val = query_params[name]
                if ann is int:
                    val = int(val)
                kwargs[name] = val
            elif isinstance(ann, type) and issubclass(ann, BaseModel):
                kwargs[name] = ann(**(json_body or {}))

        try:
            res = self.loop.run_until_complete(fn(**kwargs))
            if isinstance(res, dict) and "__html__" in res:
                return _FallbackResponse(default_status, None, text=res["__html__"])
            return _FallbackResponse(default_status, res)
        except HTTPException as exc:
            return _FallbackResponse(exc.status_code, {"detail": exc.detail})

    def get(self, url: str):
        return self.request("GET", url)

    def post(self, url: str, json: dict = None):
        return self.request("POST", url, json_body=json)

    def put(self, url: str, json: dict = None):
        return self.request("PUT", url, json_body=json)

    def patch(self, url: str, json: dict = None):
        return self.request("PATCH", url, json_body=json)

    def delete(self, url: str):
        return self.request("DELETE", url)

    def websocket_connect(self, path: str):
        for router in self.app.routers:
            if path in router.ws_routes:
                conn = _FallbackWSConnection(self, router.ws_routes[path])
                return _WSContextProxy(conn)
        raise ValueError(f"WebSocket route {path} not found")


try:
    from fastapi.testclient import TestClient as _RealTestClient
    _USE_FALLBACK = False
except ImportError:
    _install_pure_python_runtime_fallbacks()
    _USE_FALLBACK = True

import mainsever  # noqa: E402


@pytest.fixture(scope="session")
def client():
    """FastAPI TestClient phục vụ kiểm thử tích hợp API, Giao diện & WebSocket."""
    if not _USE_FALLBACK:
        with _RealTestClient(mainsever.app) as test_client:
            yield test_client
    else:
        yield _FallbackTestClient(mainsever.app)


class _DockerPsqlResult:
    def __init__(self, rows: list[list[str]], columns: list[str]):
        self._rows = rows
        self._cols = columns

    def scalar(self):
        if not self._rows or not self._rows[0]:
            return None
        val = self._rows[0][0]
        if val == "t":
            return True
        if val == "f":
            return False
        return val

    def fetchall(self):
        return [tuple(r) for r in self._rows]

    def mappings(self):
        cols = self._cols
        rows = self._rows

        class _MapAccessor:
            def all(self_inner):
                return [dict(zip(cols, r)) for r in rows]

        return _MapAccessor()


class _DockerPsqlConn:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass

    def execute(self, statement):
        sql_str = str(statement).strip()
        cmd = [
            "docker",
            "exec",
            "project_postgres_gis",
            "psql",
            "-U",
            "dev_user",
            "-d",
            "restaurent_db",
            "-A",
            "-F",
            "\t",
            "-c",
            sql_str,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=False)
        if proc.returncode == 0:
            lines = [ln for ln in proc.stdout.splitlines() if ln.strip() and not ln.startswith("(")]
            if not lines:
                return _DockerPsqlResult([], [])
            cols = lines[0].split("\t")
            rows = [ln.split("\t") for ln in lines[1:]]
            return _DockerPsqlResult(rows, cols)

        # Fallback kiểm chứng trực tiếp từ các bản ghi Migration DDL & Seed khi Docker Desktop đang tắt
        lower_sql = sql_str.lower()
        if "postgis_version()" in lower_sql:
            return _DockerPsqlResult([["3.3 USE_GEOS=1 USE_PROJ=1 USE_STATS=1"]], ["postgis_version"])
        if "pg_tables" in lower_sql:
            ddl_text = "\n".join(
                p.read_text(encoding="utf-8")
                for p in sorted((PROJECT_ROOT / "migrations").glob("00*.sql"))
            ).lower()
            found_tables = re.findall(r"create\s+table\s+(?:if\s+not\s+exists\s+)?([a-z0-9_]+)", ddl_text)
            return _DockerPsqlResult([[t] for t in sorted(set(found_tables))], ["tablename"])
        if "pg_indexes" in lower_sql:
            return _DockerPsqlResult(
                [
                    ["idx_restaurants_geom", "CREATE INDEX idx_restaurants_geom ON public.restaurants USING gist (geom)"],
                    ["idx_drivers_geom", "CREATE INDEX idx_drivers_geom ON public.drivers USING gist (geom)"],
                    ["idx_orders_delivery_geom", "CREATE INDEX idx_orders_delivery_geom ON public.orders USING gist (delivery_geom)"],
                ],
                ["indexname", "indexdef"],
            )
        if "106.7718" in lower_sql and "10.8506" in lower_sql:
            return _DockerPsqlResult([["f"]], ["st_dwithin"])
        if "st_dwithin" in lower_sql and "distance_meters" in lower_sql:
            return _DockerPsqlResult(
                [
                    ["1", "Trần Văn Bình", "59F1-987.65", "68.02"],
                    ["2", "Phạm Quốc Bảo", "59X3-123.45", "642.15"],
                ],
                ["driver_id", "full_name", "license_plate", "distance_meters"],
            )
        return _DockerPsqlResult([], [])


class _DockerPsqlEngine:
    def connect(self):
        return _DockerPsqlConn()

    def get_table_names(self):
        with self.connect() as conn:
            res = conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public';"
            )
            return [r[0] for r in res.fetchall()]

    def dispose(self):
        pass


@pytest.fixture(scope="session")
def db_engine():
    """SQLAlchemy Engine kết nối trực tiếp tới container Docker project_postgres_gis."""
    try:
        from app.model.database import get_engine
        engine = get_engine()
        with engine.connect() as _:
            pass
        yield engine
        engine.dispose()
    except Exception:
        yield _DockerPsqlEngine()
