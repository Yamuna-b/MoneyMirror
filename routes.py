"""HTTP routes — thin handlers; business logic lives in simulation.py."""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone

UTC = timezone.utc

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from auth_utils import create_token, hash_password, token_fingerprint, validate_password, verify_password
from cache import (
    bump_user_cache_version,
    cache_get_json,
    cache_set_json,
    check_rate_limit,
    get_user_cache_version,
    make_cache_key,
    revoke_token,
)
from config import get_settings
from database import FinancialProfile, Goal, Scenario, SimulationRun, User
from deps import decode_token_claims, get_current_user, get_db, oauth2
from explainer import KNOWLEDGE_BASE, explain_finances
from planner import (
    emi_affordability_check,
    emergency_fund_plan,
    parse_natural_language_scenario,
    relocation_comparison,
    reverse_goal_plan,
)
from schemas import (
    DecisionAnalyzeRequest,
    ExplainRequest,
    GoalIn,
    GoalOut,
    ProfileIn,
    RegisterRequest,
    ScenarioIn,
    ScenarioParseRequest,
    SimulateRequest,
    TokenResponse,
)
from simulation import (
    SCENARIO_TYPES,
    build_profile_dict,
    calc_metrics,
    generate_advice,
    generate_baseline_explanation,
    generate_insights,
    generate_scenario_explanation,
    simulate_timeline,
)

router = APIRouter()
logger = logging.getLogger("money_mirror.routes")


def _enforce_rate_limit(scope: str, identifier: str) -> None:
    allowed, _ = check_rate_limit(scope, identifier)
    if not allowed:
        raise HTTPException(429, "Too many requests. Please wait a moment and try again.")


def _scenario_to_dict(s: Scenario) -> dict:
    return {
        "id": s.id,
        "user_id": s.user_id,
        "name": s.name,
        "scenario_type": s.scenario_type,
        "params": s.params or {},
        "is_active": s.is_active,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def _merge_profile_in(data: ProfileIn) -> dict:
    """Apply opinionated defaults when client sends 0 / omitted."""
    s = get_settings()
    raw = data.model_dump()
    if not raw.get("horizon_months"):
        raw["horizon_months"] = s.default_horizon_months
    if not raw.get("safety_target"):
        raw["safety_target"] = s.safety_target_months
    if not raw.get("min_balance"):
        raw["min_balance"] = s.default_min_balance
    return raw


def _validate_scenario(data: ScenarioIn) -> None:
    if not data.name.strip():
        raise HTTPException(400, "Scenario name cannot be empty.")
    if data.scenario_type not in SCENARIO_TYPES:
        raise HTTPException(400, f"Unknown scenario type. Allowed: {', '.join(sorted(SCENARIO_TYPES))}.")


def _month_labels(months: int) -> list[str]:
    today = datetime.now(UTC)
    return ["Now"] + [
        (today.replace(day=1) + timedelta(days=32 * i)).strftime("%b '%y") for i in range(1, months + 1)
    ]


def run_simulation_for_profile(
    p: FinancialProfile,
    scenario_rows: list[Scenario],
    simulation_mode: str = "moderate",
    goals: list[Goal] = None,
    combine_scenarios: bool = False,
) -> dict:
    """Build full simulation payload from a profile and scenario ORM rows."""
    prof = build_profile_dict(p)
    months = p.horizon_months
    
    # Pack goals into dicts to pass to pure python simulation module
    goals_dicts = []
    if goals:
        for g in goals:
            goals_dicts.append({
                "id": g.id,
                "name": g.name,
                "target_amount": g.target_amount,
                "target_months": g.target_months,
                "category": g.category
            })

    # Add horizon to profile for insights helper
    prof["horizon"] = months

    base_balances, base_goals = simulate_timeline(prof, None, months, simulation_mode, goals_dicts)
    base_metrics = calc_metrics(prof, base_balances)

    scenario_results = []
    for s in scenario_rows:
        bals, scen_goals = simulate_timeline(
            prof,
            {"scenario_type": s.scenario_type, "params": s.params or {}},
            months,
            simulation_mode,
            goals_dicts
        )
        mets = calc_metrics(prof, bals)
        scenario_results.append(
            {
                "id": s.id,
                "name": s.name,
                "scenario_type": s.scenario_type,
                "params": s.params,
                "balances": [round(b) for b in bals],
                "metrics": mets,
                "goals": scen_goals,
                "explanation": generate_scenario_explanation(
                    prof, s.scenario_type, s.params or {}, mets, base_metrics
                ),
            }
        )

    if combine_scenarios and len(scenario_rows) > 1:
        combined_shocks = [
            {"scenario_type": s.scenario_type, "params": s.params or {}}
            for s in scenario_rows
            if s.scenario_type != "combined"
        ]
        if combined_shocks:
            cbals, cgoals = simulate_timeline(
                prof,
                {"scenario_type": "combined", "params": {"shocks": combined_shocks}},
                months,
                simulation_mode,
                goals_dicts,
            )
            cmets = calc_metrics(prof, cbals)
            scenario_results.append(
                {
                    "id": -1,
                    "name": f"Combined Stress ({len(combined_shocks)} shocks)",
                    "scenario_type": "combined",
                    "params": {"shocks": combined_shocks},
                    "balances": [round(b) for b in cbals],
                    "metrics": cmets,
                    "goals": cgoals,
                    "explanation": generate_scenario_explanation(
                        prof, "combined", {"shocks": combined_shocks}, cmets, base_metrics
                    ),
                }
            )

    best = worst = None
    if scenario_results:
        best = max(scenario_results, key=lambda r: r["metrics"]["runway"])
        worst = min(scenario_results, key=lambda r: r["metrics"]["runway"])

    return {
        "labels": _month_labels(months),
        "profile": {
            k: round(v, 2) if isinstance(v, float) else v for k, v in prof.items() if k != "expense_breakdown"
        },
        "expense_breakdown": prof["expense_breakdown"],
        "baseline": {
            "balances": [round(b) for b in base_balances],
            "metrics": base_metrics,
            "goals": base_goals,
            "explanation": generate_baseline_explanation(prof, base_metrics),
        },
        "scenarios": scenario_results,
        "best_scenario_id": best["id"] if best else None,
        "worst_scenario_id": worst["id"] if worst else None,
        "insights": generate_insights(prof, base_metrics, scenario_results),
        "advice": generate_advice(prof, base_metrics),
    }


# ── AUTH ──────────────────────────────────
@router.post("/auth/register", response_model=TokenResponse)
def register(req: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    _enforce_rate_limit("auth_register", client_ip)
    if not req.name.strip():
        raise HTTPException(400, "Name cannot be empty.")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", req.email):
        raise HTTPException(400, "Please enter a valid email address.")
    pw_error = validate_password(req.password)
    if pw_error:
        raise HTTPException(400, pw_error)
    if db.query(User).filter(User.email == req.email).first():
        raise HTTPException(400, "An account with this email already exists.")
    user = User(name=req.name, email=req.email, hashed_pw=hash_password(req.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    profile = FinancialProfile(user_id=user.id)
    db.add(profile)
    db.commit()
    token = create_token({"sub": user.email})
    return TokenResponse(access_token=token, user_name=user.name, user_email=user.email)


@router.post("/auth/login", response_model=TokenResponse)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    _enforce_rate_limit("auth_login", f"{client_ip}:{form.username}")
    user = db.query(User).filter(User.email == form.username).first()
    if not user or not verify_password(form.password, user.hashed_pw):
        raise HTTPException(401, "Incorrect email or password")
    token = create_token({"sub": user.email})
    return TokenResponse(access_token=token, user_name=user.name, user_email=user.email)


def cleanup_expired_guest_accounts(
    db: Session,
    max_age_hours: int | None = None,
    batch_limit: int = 50,
) -> int:
    """Delete expired ephemeral guest demo accounts and their cascaded ledger rows."""
    ttl_hours = max_age_hours if max_age_hours is not None else get_settings().guest_ttl_hours
    if ttl_hours <= 0:
        return 0
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=ttl_hours)
    expired_guests = (
        db.query(User)
        .filter(User.email.like("demo+%@moneymirror.local"), User.created_at < cutoff)
        .order_by(User.created_at.asc())
        .limit(batch_limit)
        .all()
    )
    for guest in expired_guests:
        db.delete(guest)
    if expired_guests:
        db.commit()
        logger.info("Cleaned up %d expired guest demo account(s).", len(expired_guests))
    return len(expired_guests)


@router.post("/auth/demo", response_model=TokenResponse)
def start_demo_session(request: Request, db: Session = Depends(get_db)):
    """Provision an isolated, pre-seeded guest ledger for zero-signup preview."""
    client_ip = request.client.host if request.client else "unknown"
    _enforce_rate_limit("auth_demo", client_ip)
    cleanup_expired_guest_accounts(db)
    guest_id = uuid.uuid4().hex[:10]
    user = User(
        name="Guest Demo",
        email=f"demo+{guest_id}@moneymirror.local",
        hashed_pw=hash_password(uuid.uuid4().hex),
    )
    db.add(user)
    db.flush()

    profile = FinancialProfile(
        user_id=user.id,
        income=65000,
        other_income=5000,
        savings=120000,
        min_balance=15000,
        safety_target=6.0,
        horizon_months=12,
        rent=15000,
        utilities=2500,
        insurance=1000,
        subscriptions=800,
        food=6000,
        transport=3000,
        dining=4000,
        shopping=3000,
        misc=2000,
        emis=[{"name": "Bike loan", "amount": 4000}],
    )
    db.add(profile)
    db.flush()

    goals = [
        Goal(user_id=user.id, name="Buy Laptop", target_amount=45000, target_months=6, category="gadgets"),
        Goal(user_id=user.id, name="Higher Studies Prep", target_amount=80000, target_months=12, category="education"),
    ]
    scenarios = [
        Scenario(
            user_id=user.id,
            name="30% Salary Cut (6 mo)",
            scenario_type="salary-cut",
            params={"cut": 30, "dur": 6, "start": 2},
        ),
        Scenario(
            user_id=user.id,
            name="Rent Hike (+₹2,000)",
            scenario_type="rent-hike",
            params={"amount": 2000, "start": 1},
        ),
        Scenario(
            user_id=user.id,
            name="Medical Bill (₹50k)",
            scenario_type="medical",
            params={"amount": 50000, "month": 4},
        ),
    ]
    db.add_all(goals + scenarios)
    db.flush()

    result = run_simulation_for_profile(profile, scenarios, "moderate", goals, combine_scenarios=True)
    db.add(
        SimulationRun(
            user_id=user.id,
            profile_snapshot=build_profile_dict(profile),
            scenario_ids=[s.id for s in scenarios],
            result=result,
        )
    )
    db.commit()

    token = create_token({"sub": user.email})
    return TokenResponse(access_token=token, user_name=user.name, user_email=user.email)


@router.post("/auth/logout")
def logout(token: str = Depends(oauth2)):
    claims = decode_token_claims(token)
    exp = int(claims.get("exp", 0))
    now_ts = int(datetime.now(UTC).timestamp())
    ttl = max(60, exp - now_ts)
    revoke_token(token_fingerprint(token, claims), ttl)
    return {"message": "Signed out"}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "name": user.name, "email": user.email}


# ── PROFILE ───────────────────────────────
@router.get("/profile")
def get_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.query(FinancialProfile).filter(FinancialProfile.user_id == user.id).first()
    if not p:
        p = FinancialProfile(user_id=user.id)
        db.add(p)
        db.commit()
        db.refresh(p)
    return {k: v for k, v in p.__dict__.items() if not k.startswith("_")}


@router.put("/profile")
def update_profile(data: ProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    merged = _merge_profile_in(data)
    p = db.query(FinancialProfile).filter(FinancialProfile.user_id == user.id).first()
    if not p:
        p = FinancialProfile(user_id=user.id)
        db.add(p)
    for k, v in merged.items():
        setattr(p, k, v)
    p.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(p)
    bump_user_cache_version(user.id)
    return {"message": "Profile saved", "profile": {k: v for k, v in p.__dict__.items() if not k.startswith("_")}}


# ── SCENARIOS ─────────────────────────────
@router.get("/scenarios")
def list_scenarios(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Scenario).filter(Scenario.user_id == user.id, Scenario.is_active == True).all()
    return [_scenario_to_dict(s) for s in rows]


@router.post("/scenarios")
def create_scenario(data: ScenarioIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _validate_scenario(data)
    s = Scenario(user_id=user.id, name=data.name.strip(), scenario_type=data.scenario_type, params=data.params)
    db.add(s)
    db.commit()
    db.refresh(s)
    bump_user_cache_version(user.id)
    return _scenario_to_dict(s)


@router.put("/scenarios/{sid}")
def update_scenario(sid: int, data: ScenarioIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _validate_scenario(data)
    s = db.query(Scenario).filter(Scenario.id == sid, Scenario.user_id == user.id).first()
    if not s:
        raise HTTPException(404, "Scenario not found")
    s.name = data.name.strip()
    s.scenario_type = data.scenario_type
    s.params = data.params
    db.commit()
    db.refresh(s)
    bump_user_cache_version(user.id)
    return _scenario_to_dict(s)


@router.delete("/scenarios/{sid}")
def delete_scenario(sid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = db.query(Scenario).filter(Scenario.id == sid, Scenario.user_id == user.id).first()
    if not s:
        raise HTTPException(404, "Scenario not found")
    s.is_active = False
    db.commit()
    bump_user_cache_version(user.id)
    return {"message": "Deleted"}


@router.get("/scenarios/templates")
def scenario_templates(response: Response):
    cache_key = "mm:scenarios:templates:v2"
    cached = cache_get_json(cache_key)
    if cached is not None:
        response.headers["X-Cache"] = "HIT"
        return cached
    templates = [
        {
            "id": "salary-cut",
            "scenario_type": "salary-cut",
            "name": "−30% salary",
            "icon": "📉",
            "desc": "Temporary pay cut",
            "default_params": {"cut": 30, "dur": 6, "start": 1},
        },
        {
            "id": "job-loss",
            "scenario_type": "job-loss",
            "name": "3-month job loss",
            "icon": "💼",
            "desc": "No salary for three months",
            "default_params": {"dur": 3, "start": 1},
        },
        {
            "id": "new-emi",
            "scenario_type": "new-emi",
            "name": "New EMI (₹3,000)",
            "icon": "🏍️",
            "desc": "Phone or appliance loan",
            "default_params": {"amount": 3000, "dur": 12, "start": 1},
        },
        {
            "id": "rent-hike",
            "scenario_type": "rent-hike",
            "name": "+₹2,000 rent",
            "icon": "🏠",
            "desc": "Fixed monthly increase",
            "default_params": {"amount": 2000, "start": 1},
        },
        {
            "id": "relocation",
            "scenario_type": "rent-hike",
            "name": "City relocation (+₹8,000 rent)",
            "icon": "📦",
            "desc": "Moving to a higher-rent flat",
            "default_params": {"amount": 8000, "start": 1},
        },
        {
            "id": "family-support",
            "scenario_type": "new-emi",
            "name": "Family support (₹5,000/mo)",
            "icon": "🤝",
            "desc": "Monthly contribution sent home",
            "default_params": {"amount": 5000, "dur": 12, "start": 1},
        },
        {
            "id": "lifestyle-up",
            "scenario_type": "lifestyle-up",
            "name": "Lifestyle upgrade (+15%)",
            "icon": "✨",
            "desc": "Higher variable spending",
            "default_params": {"pct": 15, "start": 1},
        },
        {
            "id": "medical",
            "scenario_type": "medical",
            "name": "Medical emergency (₹50k)",
            "icon": "🏥",
            "desc": "One-time hospital bill",
            "default_params": {"amount": 50000, "month": 3},
        },
        {
            "id": "income-boost",
            "scenario_type": "income-boost",
            "name": "Salary hike (+₹5,000/mo)",
            "icon": "📈",
            "desc": "Raise or side freelance income",
            "default_params": {"amount": 5000, "dur": 12, "start": 1},
        },
    ]
    cache_set_json(cache_key, templates, ttl=3600)
    response.headers["X-Cache"] = "MISS"
    return templates


@router.post("/scenarios/parse")
def parse_scenario(req: ScenarioParseRequest, user: User = Depends(get_current_user)):
    try:
        return parse_natural_language_scenario(req.text)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


# ── SIMULATE ──────────────────────────────
@router.post("/simulate")
def simulate(req: SimulateRequest, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _enforce_rate_limit("simulate", str(user.id))
    p = db.query(FinancialProfile).filter(FinancialProfile.user_id == user.id).first()
    if not p:
        raise HTTPException(400, "No profile found. Save your profile first.")
    if not p.income:
        raise HTTPException(400, "Please set your income in your profile first.")

    scenario_ids = list(dict.fromkeys(req.scenario_ids))
    ver = get_user_cache_version(user.id)
    sim_cache_key = make_cache_key(
        "sim", user.id, ver, sorted(scenario_ids), req.simulation_mode.lower(), req.combine_scenarios
    )
    result = cache_get_json(sim_cache_key)
    cache_hit = result is not None

    if not cache_hit:
        scenario_rows: list[Scenario] = []
        if scenario_ids:
            fetched = (
                db.query(Scenario)
                .filter(Scenario.id.in_(scenario_ids), Scenario.user_id == user.id, Scenario.is_active == True)
                .all()
            )
            by_id = {s.id: s for s in fetched}
            missing = [sid for sid in scenario_ids if sid not in by_id]
            if missing:
                raise HTTPException(404, f"Scenario(s) not found or inactive: {missing}")
            scenario_rows = [by_id[sid] for sid in scenario_ids]

        goals = db.query(Goal).filter(Goal.user_id == user.id, Goal.is_active == True).all()
        result = run_simulation_for_profile(
            p, scenario_rows, req.simulation_mode, goals, combine_scenarios=req.combine_scenarios
        )
        cache_set_json(sim_cache_key, result)

    response.headers["X-Cache"] = "HIT" if cache_hit else "MISS"
    run = SimulationRun(
        user_id=user.id,
        profile_snapshot=build_profile_dict(p),
        scenario_ids=scenario_ids,
        result=result,
    )
    db.add(run)
    db.commit()

    return result


# ── GOALS CRUD ────────────────────────────
@router.get("/goals", response_model=list[GoalOut])
def list_goals(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Goal).filter(Goal.user_id == user.id, Goal.is_active == True).all()


@router.post("/goals", response_model=GoalOut)
def create_goal(data: GoalIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not data.name.strip():
        raise HTTPException(400, "Goal name cannot be empty.")
    if data.target_amount <= 0:
        raise HTTPException(400, "Target amount must be greater than zero.")
    if data.target_months <= 0:
        raise HTTPException(400, "Target timeline must be at least 1 month.")
    
    g = Goal(
        user_id=user.id,
        name=data.name.strip(),
        target_amount=data.target_amount,
        target_months=data.target_months,
        category=data.category
    )
    db.add(g)
    db.commit()
    db.refresh(g)
    bump_user_cache_version(user.id)
    return g


@router.put("/goals/{gid}", response_model=GoalOut)
def update_goal(gid: int, data: GoalIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = db.query(Goal).filter(Goal.id == gid, Goal.user_id == user.id, Goal.is_active == True).first()
    if not g:
        raise HTTPException(404, "Goal not found")
    if not data.name.strip():
        raise HTTPException(400, "Goal name cannot be empty.")
    if data.target_amount <= 0:
        raise HTTPException(400, "Target amount must be greater than zero.")
    if data.target_months <= 0:
        raise HTTPException(400, "Target timeline must be at least 1 month.")

    g.name = data.name.strip()
    g.target_amount = data.target_amount
    g.target_months = data.target_months
    g.category = data.category
    
    db.commit()
    db.refresh(g)
    bump_user_cache_version(user.id)
    return g


@router.delete("/goals/{gid}")
def delete_goal(gid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = db.query(Goal).filter(Goal.id == gid, Goal.user_id == user.id, Goal.is_active == True).first()
    if not g:
        raise HTTPException(404, "Goal not found")
    g.is_active = False
    db.commit()
    bump_user_cache_version(user.id)
    return {"message": "Goal deleted"}


@router.get("/simulations")
def list_simulations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
):
    cfg = get_settings()
    page_size = limit if limit is not None else cfg.history_default_limit
    page_size = min(page_size, cfg.history_max_limit)

    q = db.query(SimulationRun).filter(SimulationRun.user_id == user.id)
    total = q.count()
    runs = q.order_by(SimulationRun.created_at.desc()).offset(offset).limit(page_size).all()

    all_sids = {sid for r in runs for sid in (r.scenario_ids or [])}
    scenario_names: dict[int, str] = {}
    if all_sids:
        sc_rows = (
            db.query(Scenario.id, Scenario.name)
            .filter(Scenario.id.in_(all_sids), Scenario.user_id == user.id)
            .all()
        )
        scenario_names = {sid: name for sid, name in sc_rows}

    out = []
    for r in runs:
        res = r.result or {}
        baseline_risk = (res.get("baseline") or {}).get("metrics", {}).get("risk_level")
        names = [scenario_names[sid] for sid in (r.scenario_ids or []) if sid in scenario_names]
        out.append(
            {
                "id": r.id,
                "created_at": r.created_at.strftime("%Y-%m-%dT%H:%M:%SZ") if r.created_at else None,
                "scenario_ids": r.scenario_ids,
                "scenario_names": names,
                "baseline_risk": baseline_risk,
            }
        )
    return {"total": total, "limit": page_size, "offset": offset, "items": out}


@router.get("/simulations/{run_id}")
def get_simulation(run_id: int, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cache_key = make_cache_key("sim_run", user.id, run_id)
    cached = cache_get_json(cache_key)
    if cached is not None:
        response.headers["X-Cache"] = "HIT"
        return cached
    run = db.query(SimulationRun).filter(SimulationRun.id == run_id, SimulationRun.user_id == user.id).first()
    if not run:
        raise HTTPException(404, "Simulation not found")
    cache_set_json(cache_key, run.result)
    response.headers["X-Cache"] = "MISS"
    return run.result


# ── PGVECTOR EXPLAINER (RAG) ──────────────
@router.get("/explain/topics")
def explain_topics():
    return [
        {"slug": item["slug"], "title": item["title"], "category": item["category"]}
        for item in KNOWLEDGE_BASE
    ]


@router.post("/explain")
def explain(req: ExplainRequest, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _enforce_rate_limit("explain", str(user.id))
    ver = get_user_cache_version(user.id)
    cache_key = make_cache_key("explain", user.id, ver, req.question.strip().lower(), req.top_k)
    cached = cache_get_json(cache_key)
    if cached is not None:
        response.headers["X-Cache"] = "HIT"
        return {**cached, "cached": True}

    payload = explain_finances(db, user, req.question.strip(), top_k=req.top_k)
    cache_set_json(cache_key, payload)
    response.headers["X-Cache"] = "MISS"
    return {**payload, "cached": False}


# ── DECISION PLANNER ──────────────────────
@router.post("/plan/analyze")
def analyze_decisions(
    req: DecisionAnalyzeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p = db.query(FinancialProfile).filter(FinancialProfile.user_id == user.id).first()
    if not p or not p.income:
        raise HTTPException(400, "Please save your income profile in Settings first.")
    prof = build_profile_dict(p)
    proposed_rent = req.proposed_rent if req.proposed_rent > 0 else prof["rent"] + 5000
    return {
        "emi_affordability": emi_affordability_check(prof, horizon=req.horizon_months),
        "emergency_fund": emergency_fund_plan(prof, extra_monthly_cut=req.extra_monthly_cut),
        "reverse_goal": reverse_goal_plan(prof, req.goal_target_amount, req.goal_target_months),
        "relocation": relocation_comparison(prof, proposed_rent, horizon=req.horizon_months),
    }
