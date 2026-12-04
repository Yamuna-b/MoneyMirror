"""Tests for income-stop runway distinction, combined shocks, NL parser, and decision planner."""
from __future__ import annotations

import types

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import cache
from database import Base
from deps import get_db
from main import app
from planner import (
    emi_affordability_check,
    emergency_fund_plan,
    parse_natural_language_scenario,
    relocation_comparison,
    reverse_goal_plan,
)
from simulation import build_profile_dict, calc_metrics, generate_baseline_explanation, simulate_timeline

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


def _sample_profile():
    return build_profile_dict(
        types.SimpleNamespace(
            income=45000,
            other_income=0,
            savings=80000,
            min_balance=20000,
            safety_target=6.0,
            horizon_months=12,
            rent=12000,
            utilities=2500,
            insurance=1000,
            subscriptions=500,
            food=7000,
            transport=3000,
            dining=2000,
            shopping=2500,
            misc=1500,
            emis=[{"name": "Existing EMI", "amount": 6000}],
        )
    )


def test_income_stop_runway_vs_baseline_runway():
    prof = _sample_profile()
    bals, _ = simulate_timeline(prof, None, 12, "moderate")
    m = calc_metrics(prof, bals)

    assert m["runway"] == 12
    assert m["income_stop_runway"] == pytest.approx(1.6, abs=0.05)
    assert m["income_stop_risk_month"] == 2
    assert m["risk_level"] == "high"

    expl = generate_baseline_explanation(prof, m)
    assert "month 2" in expl.lower()
    assert "comfort threshold" in expl.lower()


def test_combined_shocks_and_income_boost():
    prof = _sample_profile()
    combined = {
        "scenario_type": "combined",
        "params": {
            "shocks": [
                {"scenario_type": "new-emi", "params": {"amount": 4000, "dur": 12, "start": 1}},
                {"scenario_type": "rent-hike", "params": {"amount": 1500, "start": 1}},
                {"scenario_type": "medical", "params": {"amount": 25000, "month": 4}},
            ]
        },
    }
    base_bals, _ = simulate_timeline(prof, None, 6, "moderate")
    comb_bals, _ = simulate_timeline(prof, combined, 6, "moderate")
    assert comb_bals[4] < base_bals[4] - 40000

    boost = {"scenario_type": "income-boost", "params": {"amount": 5000, "dur": 6, "start": 1}}
    boost_bals, _ = simulate_timeline(prof, boost, 6, "moderate")
    assert boost_bals[-1] > base_bals[-1] + 30000


def test_decision_planner_calculators():
    prof = _sample_profile()
    emi = emi_affordability_check(prof, horizon=12)
    assert emi["safe_max_emi"] > 0
    assert emi["caution_max_emi"] >= emi["safe_max_emi"]
    assert emi["by_mode"]["aggressive"] >= emi["by_mode"]["conservative"]

    ef = emergency_fund_plan(prof, extra_monthly_cut=2000)
    assert ef["target_amount"] == 228000
    assert ef["shortfall"] == 148000
    assert ef["months_at_current_surplus"] == 22
    assert ef["months_with_cut"] == 17
    assert ef["months_saved"] == 5

    rev = reverse_goal_plan(prof, target_amount=50000, target_months=6)
    assert rev["feasible"] is True
    assert rev["shortfall"] == 0

    rel = relocation_comparison(prof, new_rent=20000, horizon=12)
    assert rel["new_monthly_surplus"] == -1000
    assert rel["rent_delta"] == 8000


def test_nl_scenario_parser():
    parsed = parse_natural_language_scenario(
        "What if I take a ₹4,000 EMI for 12 months and my rent increases by ₹1,500 and a ₹25,000 medical bill in month 4?"
    )
    assert parsed["scenario_type"] == "combined"
    shocks = parsed["params"]["shocks"]
    assert len(shocks) == 3
    types_found = {s["scenario_type"] for s in shocks}
    assert types_found == {"new-emi", "rent-hike", "medical"}


def test_planner_and_combined_simulate_endpoints(client):
    reg = client.post(
        "/api/auth/register",
        json={"name": "Planner User", "email": "planner@moneymirror.com", "password": "Password1"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    client.put(
        "/api/profile",
        json={
            "income": 45000,
            "other_income": 0,
            "savings": 80000,
            "min_balance": 20000,
            "rent": 12000,
            "utilities": 2500,
            "insurance": 1000,
            "subscriptions": 500,
            "food": 7000,
            "transport": 3000,
            "dining": 2000,
            "shopping": 2500,
            "misc": 1500,
            "emis": [{"name": "EMI", "amount": 6000}],
            "horizon_months": 12,
            "safety_target": 6.0,
        },
        headers=headers,
    )

    s1 = client.post(
        "/api/scenarios",
        json={"name": "New EMI", "scenario_type": "new-emi", "params": {"amount": 4000, "dur": 12, "start": 1}},
        headers=headers,
    ).json()["id"]
    s2 = client.post(
        "/api/scenarios",
        json={"name": "Rent Hike", "scenario_type": "rent-hike", "params": {"amount": 1500, "start": 1}},
        headers=headers,
    ).json()["id"]

    sim = client.post(
        "/api/simulate",
        json={"scenario_ids": [s1, s2], "simulation_mode": "moderate", "combine_scenarios": True},
        headers=headers,
    )
    assert sim.status_code == 200
    scen_names = [s["name"] for s in sim.json()["scenarios"]]
    assert any("Combined Stress" in n for n in scen_names)

    parsed = client.post(
        "/api/scenarios/parse",
        json={"text": "What if I get a ₹5,000 raise?"},
        headers=headers,
    )
    assert parsed.status_code == 200
    assert parsed.json()["scenario_type"] == "income-boost"

    plan = client.post(
        "/api/plan/analyze",
        json={"horizon_months": 12, "extra_monthly_cut": 2000, "goal_target_amount": 100000, "goal_target_months": 6, "proposed_rent": 20000},
        headers=headers,
    )
    assert plan.status_code == 200
    data = plan.json()
    assert "emi_affordability" in data
    assert "emergency_fund" in data
    assert "reverse_goal" in data
    assert "relocation" in data
