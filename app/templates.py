"""Shared template globals for every actor."""

from fastapi.templating import Jinja2Templates
from app.release import PROJECT_ROOT, RELEASE, asset_url

templates = Jinja2Templates(directory=str(PROJECT_ROOT / "public" / "templates"))
templates.env.globals.update(asset_url=asset_url, app_release=RELEASE)
