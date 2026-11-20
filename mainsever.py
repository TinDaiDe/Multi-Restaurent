from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
import importlib
from pathlib import Path
import Routers
app = FastAPI()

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