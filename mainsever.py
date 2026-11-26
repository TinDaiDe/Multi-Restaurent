from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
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


app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def browser_asset_policy(request, call_next):
    response = await call_next(request)
    response.headers["X-LaBep-Release"] = RELEASE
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
