"""Tests for production DB fail-fast, guest account cleanup, batched queries, and Alembic migrations."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import cache
import database
from config import clear_settings_cache
from database import Base, FinancialProfile, Scenario, User
from deps import get_db
from main import app
from routes import cleanup_expired_guest_accounts

UTC = timezone.utc

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def clean_cache():
    cache.reset_cache_state()
    yield
    cache.reset_cache_state()


@pytest.fixture
def db_session():
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_production_init_db_fails_fast(monkeypatch):
    class FailingEngine:
        class dialect:
            name = "postgresql"

        def begin(self):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setenv("MM_ENV", "production")
    monkeypatch.setenv("MM_SECRET_KEY", "x" * 40)
    clear_settings_cache()

    orig_engine = database.engine
    orig_is_sqlite = database._is_sqlite
    orig_session = database.SessionLocal
    orig_url = database.DATABASE_URL

    try:
        monkeypatch.setattr(database, "_is_sqlite", False)
        monkeypatch.setattr(database, "engine", FailingEngine())
        monkeypatch.setattr(
            Base.metadata,
            "create_all",
            lambda bind=None: (_ for _ in ()).throw(OperationalError("CREATE", {}, Exception("db down"))),
        )
        with pytest.raises(OperationalError):
            database.init_db()
    finally:
        database.engine = orig_engine
        database._is_sqlite = orig_is_sqlite
        database.SessionLocal = orig_session
        database.DATABASE_URL = orig_url
        clear_settings_cache()


def test_development_init_db_falls_back_to_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv("MM_ENV", "development")
    clear_settings_cache()

    orig_engine = database.engine
    orig_is_sqlite = database._is_sqlite
    orig_session = database.SessionLocal
    orig_url = database.DATABASE_URL
    orig_default = database.DEFAULT_SQLITE_PATH
    fallback_db = tmp_path / "fallback.db"

    try:
        monkeypatch.setattr(database, "_is_sqlite", False)
        monkeypatch.setattr(database, "DEFAULT_SQLITE_PATH", fallback_db)
        failing_pg = create_engine("postgresql+psycopg2://invalid:invalid@127.0.0.1:1/missing")
        monkeypatch.setattr(database, "engine", failing_pg)
        database.init_db()
        assert database._is_sqlite is True
        assert fallback_db.exists()
        database.engine.dispose()
    finally:
        database.engine = orig_engine
        database._is_sqlite = orig_is_sqlite
        database.SessionLocal = orig_session
        database.DATABASE_URL = orig_url
        database.DEFAULT_SQLITE_PATH = orig_default
        clear_settings_cache()


def test_guest_cleanup_removes_only_expired_guests(db_session):
    now = datetime.now(UTC).replace(tzinfo=None)
    expired_guest = User(
        name="Guest Demo",
        email="demo+expired01@moneymirror.local",
        hashed_pw="hash",
        created_at=now - timedelta(hours=48),
    )
    fresh_guest = User(
        name="Guest Demo",
        email="demo+fresh001@moneymirror.local",
        hashed_pw="hash",
        created_at=now - timedelta(hours=1),
    )
    regular_user = User(
        name="Regular User",
        email="regular@example.com",
        hashed_pw="hash",
        created_at=now - timedelta(hours=120),
    )
    db_session.add_all([expired_guest, fresh_guest, regular_user])
    db_session.flush()

    for u in (expired_guest, fresh_guest, regular_user):
        db_session.add(FinancialProfile(user_id=u.id, income=50000))
        db_session.add(Scenario(user_id=u.id, name="Test", scenario_type="rent-hike", params={"amount": 1000}))
    db_session.flush()

    removed = cleanup_expired_guest_accounts(db_session, max_age_hours=24)
    assert removed == 1

    remaining_emails = {u.email for u in db_session.query(User).all()}
    assert remaining_emails == {"demo+fresh001@moneymirror.local", "regular@example.com"}
    assert db_session.query(FinancialProfile).count() == 2
    assert db_session.query(Scenario).count() == 2


def test_batched_simulate_preserves_order_and_404(client):
    reg = client.post("/api/auth/register", json={"name": "Batch", "email": "batch@example.com", "password": "Password1"})
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    client.put("/api/profile", json={"income": 60000, "savings": 100000, "horizon_months": 12}, headers=headers)

    s1 = client.post("/api/scenarios", json={"name": "First", "scenario_type": "rent-hike", "params": {"amount": 1000}}, headers=headers).json()["id"]
    s2 = client.post("/api/scenarios", json={"name": "Second", "scenario_type": "medical", "params": {"amount": 20000, "month": 2}}, headers=headers).json()["id"]

    res = client.post("/api/simulate", json={"scenario_ids": [s2, s1]}, headers=headers)
    assert res.status_code == 200
    assert [s["id"] for s in res.json()["scenarios"]] == [s2, s1]

    miss = client.post("/api/simulate", json={"scenario_ids": [s1, 999999]}, headers=headers)
    assert miss.status_code == 404

    hist = client.get("/api/simulations", headers=headers).json()
    assert hist["items"][0]["scenario_names"] == ["Second", "First"]


def test_alembic_upgrade_check_and_downgrade(tmp_path, monkeypatch):
    repo_root = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "alembic_verify.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("MM_DATABASE_URL", db_url)

    cfg = AlembicConfig(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")
    command.check(cfg)

    verify_engine = create_engine(db_url)
    tables = set(inspect(verify_engine).get_table_names())
    verify_engine.dispose()
    assert {
        "users",
        "financial_profiles",
        "scenarios",
        "goals",
        "simulation_runs",
        "knowledge_chunks",
        "alembic_version",
    }.issubset(tables)

    command.downgrade(cfg, "base")
    verify_engine2 = create_engine(db_url)
    tables_after = set(inspect(verify_engine2).get_table_names())
    verify_engine2.dispose()
    assert "users" not in tables_after
