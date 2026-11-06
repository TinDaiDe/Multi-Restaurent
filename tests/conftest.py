"""Cấu hình PyTest chung cho toàn bộ bộ kiểm thử M4 (QA & Testing)."""
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import mainsever  # noqa: E402
from app.model.database import get_engine  # noqa: E402


@pytest.fixture(scope="session")
def client() -> TestClient:
    """FastAPI TestClient phục vụ kiểm thử tích hợp API, Giao diện & WebSocket."""
    with TestClient(mainsever.app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def db_engine():
    """SQLAlchemy Engine kết nối trực tiếp tới container Docker project_postgres_gis."""
    engine = get_engine()
    yield engine
    engine.dispose()
