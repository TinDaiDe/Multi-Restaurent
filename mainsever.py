from fastapi import FastAPI
import importlib
from pathlib import Path
import Routers
app = FastAPI()

router_dir =  Path(__file__).parent / "Routers"

for file in router_dir.glob("*.py"):
    if file.stem == "__init__":
        continue
    module_name = f"Routers.{file.stem}"
    module = importlib.import_module(module_name)
    if hasattr(module, "router"):
        app.include_router(module.router)