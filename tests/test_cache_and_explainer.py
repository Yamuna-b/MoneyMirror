"""Tests for Redis caching, rate limiting, JWT revocation, and pgvector RAG explainer."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import cache
from config import clear_settings_cache
from database import Base
from deps import get_db
from explainer import cosine_similarity, embed_text
from main import app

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
def client():
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    def override_get_db():
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    session.close()
    transaction.rollback()
    connection.close()


def _register_and_seed_profile(client: TestClient, email: str = "rag@moneymirror.com") -> dict[str, str]:
    res = client.post(
        "/api/auth/register",
        json={"name": "RAG Tester", "email": email, "password": "Password1"},
    )
    assert res.status_code == 200
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    prof = {
        "income": 60000,
        "other_income": 0,
        "savings": 90000,
        "min_balance": 10000,
        "rent": 15000,
        "utilities": 2000,
        "insurance": 1000,
        "subscriptions": 500,
        "food": 5000,
        "transport": 2000,
        "dining": 3000,
        "shopping": 2000,
        "misc": 1000,
        "emis": [{"name": "Bike", "amount": 5000}],
        "horizon_months": 12,
        "safety_target": 6.0,
    }
    assert client.put("/api/profile", json=prof, headers=headers).status_code == 200
    return headers


def test_simulation_caching_and_invalidation(client):
    headers = _register_and_seed_profile(client, "cache@moneymirror.com")

    r1 = client.post("/api/simulate", json={"scenario_ids": [], "simulation_mode": "moderate"}, headers=headers)
    assert r1.status_code == 200
    assert r1.headers.get("X-Cache") == "MISS"

    r2 = client.post("/api/simulate", json={"scenario_ids": [], "simulation_mode": "moderate"}, headers=headers)
    assert r2.status_code == 200
    assert r2.headers.get("X-Cache") == "HIT"
    assert r2.json()["baseline"]["metrics"] == r1.json()["baseline"]["metrics"]

    # Mutating profile must invalidate user's cached simulation
    updated = client.get("/api/profile", headers=headers).json()
    updated["savings"] = 180000
    assert client.put("/api/profile", json=updated, headers=headers).status_code == 200

    r3 = client.post("/api/simulate", json={"scenario_ids": [], "simulation_mode": "moderate"}, headers=headers)
    assert r3.status_code == 200
    assert r3.headers.get("X-Cache") == "MISS"


def test_jwt_logout_revocation(client):
    headers = _register_and_seed_profile(client, "logout@moneymirror.com")
    assert client.get("/api/auth/me", headers=headers).status_code == 200

    out = client.post("/api/auth/logout", headers=headers)
    assert out.status_code == 200

    blocked = client.get("/api/auth/me", headers=headers)
    assert blocked.status_code == 401
    assert "revoked" in blocked.json()["detail"].lower()


def test_rate_limiter_blocks_after_limit(monkeypatch, client):
    monkeypatch.setenv("MM_RATE_LIMIT_PER_MINUTE", "2")
    clear_settings_cache()
    try:
        assert cache.check_rate_limit("test_scope", "user1")[0] is True
        assert cache.check_rate_limit("test_scope", "user1")[0] is True
        allowed, remaining = cache.check_rate_limit("test_scope", "user1")
        assert allowed is False
        assert remaining == 0
    finally:
        monkeypatch.delenv("MM_RATE_LIMIT_PER_MINUTE", raising=False)
        clear_settings_cache()


def test_explainer_rag_and_caching(client):
    topics = client.get("/api/explain/topics")
    assert topics.status_code == 200
    assert len(topics.json()) >= 5

    headers = _register_and_seed_profile(client, "explain@moneymirror.com")
    q = {"question": "Can I afford a new EMI loan without hurting my DTI?", "top_k": 3}

    r1 = client.post("/api/explain", json=q, headers=headers)
    assert r1.status_code == 200
    assert r1.headers.get("X-Cache") == "MISS"
    body1 = r1.json()
    assert body1["cached"] is False
    assert body1["metrics_snapshot"]["income"] == 60000
    assert any(s["slug"] == "dti-emi-guardrails" for s in body1["sources"])

    r2 = client.post("/api/explain", json=q, headers=headers)
    assert r2.status_code == 200
    assert r2.headers.get("X-Cache") == "HIT"
    assert r2.json()["cached"] is True


def test_embedding_semantic_alignment():
    v_emi = embed_text("loan emi debt dti installment")
    v_job = embed_text("job loss layoff salary income")
    v_query = embed_text("should I take a new bike EMI loan?")
    assert cosine_similarity(v_query, v_emi) > cosine_similarity(v_query, v_job)


def test_redis_backend_hook(monkeypatch):
    class FakeRedis:
        def __init__(self):
            self.store = {}

        def get(self, k):
            return self.store.get(k)

        def setex(self, k, ttl, v):
            self.store[k] = v

        def delete(self, k):
            self.store.pop(k, None)

        def incr(self, k):
            self.store[k] = str(int(self.store.get(k, "0")) + 1)
            return int(self.store[k])

        def expire(self, k, ttl):
            pass

        def ping(self):
            return True

    fake = FakeRedis()
    monkeypatch.setenv("MM_REDIS_URL", "redis://fake:6379/0")
    clear_settings_cache()
    monkeypatch.setattr(cache, "_get_redis_client", lambda: fake)
    try:
        cache.cache_set_json("mm:test:key", {"hello": "redis"}, ttl=60)
        assert cache.cache_get_json("mm:test:key") == {"hello": "redis"}
        assert cache.bump_user_cache_version(42) == 1
        assert cache.bump_user_cache_version(42) == 2
        cache.revoke_token("jti-123", 120)
        assert cache.is_token_revoked("jti-123") is True
    finally:
        monkeypatch.delenv("MM_REDIS_URL", raising=False)
        clear_settings_cache()
