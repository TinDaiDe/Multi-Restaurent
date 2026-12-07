"""Run against a disposable PostgreSQL/PostGIS database (never a real project DB)."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.model.database import get_db
from app.services.auth import issue_token
from mainsever import app
import Routers.AdminAPI as admin_router
import Routers.CustomerAPI as customer_router
import Routers.DriverAPI as driver_router
import Routers.Restaurant as merchant_router

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def engine():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL + PostGIS DB")
    engine = create_engine(url)
    # Separate schema so tables/data in public are never truncated or dropped.
    # PostGIS must already be enabled in public by the database owner.
    from uuid import uuid4

    schema = "customer_test_" + uuid4().hex
    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine.dispose()
    engine = create_engine(
        url, connect_args={"options": f"-csearch_path={schema},public"}
    )
    try:
        with engine.begin() as conn:
            for name in (
                "001_initial_core_entities.sql",
                "002_seed_sample_data.sql",
                "003_transaction_and_wallet_entities.sql",
                "004_customer_api.sql",
                "005_customer_demo_voucher.sql",
                "006_driver_admin_api.sql",
                "007_auth_and_merchant_api.sql",
                "009_gps_tracking_and_dispatch_config.sql",
                "010_complete_features.sql",
                "011_ui_integration.sql",
                "012_dispatch_generations.sql",
                "013_maps_and_delivery_demo.sql",
                "014_driver_demo_orphan.sql",
            ):
                conn.execute(
                    text((ROOT / "migrations" / name).read_text(encoding="utf-8"))
                )
        # PostgreSQL requires ALTER TYPE ... ADD VALUE to commit before new values are used.
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(
                text(
                    (ROOT / "migrations" / "015_auth_otp_and_kyc.sql").read_text(
                        encoding="utf-8"
                    )
                )
            )
            conn.execute(
                text(
                    (
                        ROOT / "migrations" / "017_security_session_and_kyc_hardening.sql"
                    ).read_text(encoding="utf-8")
                )
            )
        yield engine
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


@pytest.fixture()
def client(engine, monkeypatch, tmp_path):
    monkeypatch.setenv("DELIVERY_PROOF_DIR", str(tmp_path / "proofs"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AUTH_SECRET", "test-secret-used-only-in-automated-tests-12345")
    # API commits are allowed, but each test is contained in an outer rollback.
    connection = engine.connect()
    outer = connection.begin()
    factory = sessionmaker(bind=connection, join_transaction_mode="create_savepoint")

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    monkeypatch.setattr(customer_router, "SessionLocal", factory)
    monkeypatch.setattr(driver_router, "SessionLocal", factory)
    monkeypatch.setattr(admin_router, "SessionLocal", factory)
    monkeypatch.setattr(merchant_router, "SessionLocal", factory)
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + issue_token(4)
        client.db_factory = factory
        yield client
    app.dependency_overrides.clear()
    outer.rollback()
    connection.close()
