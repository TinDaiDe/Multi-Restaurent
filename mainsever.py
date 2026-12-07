from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
import importlib
from pathlib import Path
import Routers
from app.release import RELEASE
import asyncio
import os
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app):
    stop = asyncio.Event()
    task = None
    if os.getenv("ENABLE_BACKGROUND_MAINTENANCE", "false").lower() == "true":
        from app.services.maintenance import MaintenanceService

        task = asyncio.create_task(MaintenanceService.serve(stop))
    try:
        yield
    finally:
        stop.set()
        if task:
            await task


_is_prod = os.getenv("APP_ENV", "").strip().lower() == "production"
app = FastAPI(
    lifespan=lifespan,
    docs_url=None if _is_prod else "/docs",
    redoc_url=None if _is_prod else "/redoc",
    openapi_url=None if _is_prod else "/openapi.json",
)

_cors_origins = [
    o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()
]
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.exception_handler(404)
async def not_found_handler(request: Request, exc: StarletteHTTPException):
    accept = request.headers.get("accept", "").lower()
    if not request.url.path.startswith("/api/") and "text/html" in accept:
        return HTMLResponse(
            content=(
                "<!DOCTYPE html><html lang='vi'><head><meta charset='utf-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>404 - Không tìm thấy trang | Là Bếp</title>"
                "<style>body{font-family:system-ui,-apple-system,sans-serif;background:#faf8f5;color:#1f2937;"
                "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:24px}"
                ".card{max-width:460px;background:#fff;border:1px solid #e5e7eb;border-radius:16px;padding:32px;text-align:center}"
                "h1{margin:0 0 8px;font-size:28px;color:#b91c1c}p{margin:0 0 20px;color:#4b5563;line-height:1.5}"
                "a{display:inline-block;background:#ea580c;color:#fff;text-decoration:none;padding:10px 20px;border-radius:10px;font-weight:600}</style>"
                "</head><body><div class='card'><h1>404</h1>"
                "<p>Trang bạn tìm kiếm không tồn tại hoặc đã được di chuyển.</p>"
                "<a href='/'>Về trang chủ Là Bếp</a></div></body></html>"
            ),
            status_code=404,
        )
    return JSONResponse(
        status_code=404,
        content={"detail": getattr(exc, "detail", "Not Found")},
    )


@app.middleware("http")
async def browser_asset_policy(request, call_next):
    response = await call_next(request)
    response.headers["X-LaBep-Release"] = RELEASE
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if "text/html" in response.headers.get("content-type", ""):
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/static/") and request.url.path.endswith(
        (".js", ".css")
    ):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


project_dir = Path(__file__).parent
router_dir = project_dir / "Routers"

app.mount(
    "/static",
    StaticFiles(directory=project_dir / "public" / "static"),
    name="static",
)

for file in router_dir.glob("*.py"):
    if file.stem == "__init__":
        continue
    module_name = f"Routers.{file.stem}"
    module = importlib.import_module(module_name)
    if hasattr(module, "router"):
        app.include_router(module.router)
    if hasattr(module, "ws_router"):
        app.include_router(module.ws_router)
