"""Container entrypoint: wait for PostgreSQL/PostGIS, apply idempotent migrations, start uvicorn."""
import os
from pathlib import Path
import sys
import time

from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.model.database import get_engine
from migrations import run_migration


def wait_for_db(timeout_sec: int = 60) -> None:
    deadline = time.monotonic() + timeout_sec
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            engine = get_engine()
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except Exception as exc:
            last_err = exc
            time.sleep(2)
    raise RuntimeError(f"PostgreSQL not ready after {timeout_sec}s: {last_err}")


def main() -> None:
    wait_for_db()
    if not run_migration.run_up():
        raise RuntimeError("Database migration --up failed")
    if os.getenv("AUTO_SEED", "false").lower() == "true":
        run_migration.run_seed_full()
    port = os.getenv("PORT", "8000")
    os.execvp(
        sys.executable,
        [sys.executable, "-m", "uvicorn", "mainsever:app", "--host", "0.0.0.0", "--port", port],
    )


if __name__ == "__main__":
    main()
