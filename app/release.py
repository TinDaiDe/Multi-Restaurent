"""One release identity and content-addressed browser assets."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path

RELEASE = "2026.11.26-r3"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=128)
def asset_url(path: str) -> str:
    asset = PROJECT_ROOT / "public" / "static" / path
    digest = sha256(asset.read_bytes()).hexdigest()[:16]
    return f"/static/{path}?v={digest}"
