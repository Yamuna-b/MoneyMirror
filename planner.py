"""
Pure decision-planning calculators and natural-language scenario parser.
No FastAPI / HTTP dependencies; tested directly alongside simulation.py.
"""
from __future__ import annotations

import json
import logging
import math
import re
from typing import Any

from config import get_settings
from simulation import simulate_timeline

logger = logging.getLogger("money_mirror.planner")


def _max_emi_for_mode(profile: dict, horizon: int, mode: str, dti_cap: float = 0.50) -> int:
    """Binary-search the largest monthly new EMI keeping balance >= min_balance and DTI <= dti_cap."""
    inc = float(profile.get("income", 0) or 0)
    if inc <= 0:
        return 0
    existing_emi = float(profile.get("total_emi", 0) or 0)
    dti_headroom = max(0.0, inc * dti_cap - existing_emi)
    hi = int(dti_headroom)
    if hi < 100:
        return 0

    lo = 0
    best = 0
    min_bal = float(profile.get("min_balance", 0) or 0)
    while lo <= hi:
        mid = (lo + hi) // 2
        scen = {"scenario_type": "new-emi", "params": {"amount": mid, "dur": horizon, "start": 1}}
        bals, _ = simulate_timeline(profile, scen, horizon, mode)
        if all(b >= min_bal for b in bals[1:]):
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    # Round down to nearest ₹100 for clean recommendation
    return (best // 100) * 100


def emi_affordability_check(profile: dict, horizon: int = 12) -> dict[str, Any]:
    inc = float(profile.get("income", 0) or 0)
    existing_emi = float(profile.get("total_emi", 0) or 0)
    surplus = round(inc - float(profile.get("total_expenses", 0) or 0))
    by_mode_caution = {
        mode: _max_emi_for_mode(profile, horizon, mode, dti_cap=0.50)
        for mode in ("conservative", "moderate", "aggressive")
    }
    safe_max = _max_emi_for_mode(profile, horizon, "moderate", dti_cap=0.40)
    caution_max = by_mode_caution["moderate"]
    if safe_max > caution_max:
        safe_max = caution_max
    return {
        "safe_max_emi": safe_max,
        "caution_max_emi": caution_max,
        "by_mode": by_mode_caution,
        "current_dti": round(existing_emi / inc, 3) if inc > 0 else 0.0,
        "current_surplus": surplus,
        "horizon_months": horizon,
    }


def emergency_fund_plan(profile: dict, extra_monthly_cut: float = 2000.0) -> dict[str, Any]:
    total_exp = float(profile.get("total_expenses", 0) or 0)
    savings = float(profile.get("savings", 0) or 0)
    income = float(profile.get("income", 0) or 0)
    target_months = float(profile.get("safety_target", 6.0) or 6.0)
    target_amount = round(total_exp * target_months)
    shortfall = max(0, round(target_amount - savings))
    surplus = round(income - total_exp)

    months_current = math.ceil(shortfall / surplus) if (shortfall > 0 and surplus > 0) else (0 if shortfall == 0 else None)
    boosted_surplus = surplus + max(0.0, float(extra_monthly_cut))
    months_with_cut = (
        math.ceil(shortfall / boosted_surplus) if (shortfall > 0 and boosted_surplus > 0) else (0 if shortfall == 0 else None)
    )
    months_saved = (months_current - months_with_cut) if (months_current is not None and months_with_cut is not None) else 0

    return {
        "target_months": target_months,
        "target_amount": target_amount,
        "current_savings": round(savings),
        "shortfall": shortfall,
        "current_monthly_surplus": surplus,
        "months_at_current_surplus": months_current,
        "extra_monthly_cut": round(extra_monthly_cut),
        "months_with_cut": months_with_cut,
        "months_saved": max(0, months_saved),
    }


def reverse_goal_plan(profile: dict, target_amount: float, target_months: int) -> dict[str, Any]:
    months = max(1, int(target_months))
    bals, _ = simulate_timeline(profile, None, months, "moderate")
    projected_end = round(bals[-1])
    min_bal = float(profile.get("min_balance", 0) or 0)
    required_total = round(float(target_amount) + min_bal)
    shortfall = max(0, required_total - projected_end)
    extra_per_month = math.ceil(shortfall / months) if shortfall > 0 else 0

    # Estimate feasible timeline at current monthly surplus if no extra cuts are made
    surplus = float(profile.get("income", 0) or 0) - float(profile.get("total_expenses", 0) or 0)
    feasible_months = None
    if shortfall == 0:
        feasible_months = months
    elif surplus > 0:
        sim_bals, _ = simulate_timeline(profile, None, 60, "moderate")
        for idx in range(1, len(sim_bals)):
            if sim_bals[idx] >= required_total:
                feasible_months = idx
                break

    return {
        "target_amount": round(target_amount),
        "target_months": months,
        "projected_balance": projected_end,
        "required_balance_with_floor": required_total,
        "feasible": shortfall == 0,
        "shortfall": shortfall,
        "required_extra_monthly": extra_per_month,
        "feasible_month_without_cuts": feasible_months,
    }


def relocation_comparison(profile: dict, new_rent: float, horizon: int = 12) -> dict[str, Any]:
    cur_rent = float(profile.get("rent", 0) or 0)
    rent_delta = float(new_rent) - cur_rent
    cur_surplus = round(float(profile.get("income", 0) or 0) - float(profile.get("total_expenses", 0) or 0))
    new_surplus = round(cur_surplus - rent_delta)
    min_bal = float(profile.get("min_balance", 0) or 0)

    if rent_delta >= 0:
        scen = {"scenario_type": "rent-hike", "params": {"amount": rent_delta, "start": 1}}
        bals, _ = simulate_timeline(profile, scen, horizon, "moderate")
    else:
        scen = {"scenario_type": "income-boost", "params": {"amount": abs(rent_delta), "start": 1, "dur": horizon}}
        bals, _ = simulate_timeline(profile, scen, horizon, "moderate")

    first_risk = None
    runway = horizon
    for idx in range(1, len(bals)):
        if bals[idx] < min_bal:
            first_risk = idx
            runway = idx - 1
            break

    return {
        "current_rent": round(cur_rent),
        "new_rent": round(new_rent),
        "rent_delta": round(rent_delta),
        "current_monthly_surplus": cur_surplus,
        "new_monthly_surplus": new_surplus,
        "new_runway_months": runway,
        "first_risk_month": first_risk,
        "ending_balance": round(bals[-1]),
        "feasible": first_risk is None,
    }


def _parse_amount(raw: str) -> float:
    cleaned = raw.lower().replace(",", "").replace("₹", "").replace("rs.", "").replace("rs", "").strip()
    mult = 1.0
    if cleaned.endswith("k"):
        mult = 1000.0
        cleaned = cleaned[:-1]
    elif cleaned.endswith("l"):
        mult = 100000.0
        cleaned = cleaned[:-1]
    return float(cleaned) * mult


def _llm_parse_scenario(text: str) -> dict[str, Any] | None:
    cfg = get_settings()
    if not cfg.llm_api_key:
        return None
    try:
        import httpx

        prompt = (
            "Extract financial shocks from the user's sentence into strict JSON: "
            '{"name": "...", "shocks": [{"scenario_type": "...", "params": {...}}]}. '
            "Allowed scenario_type values: salary-cut (cut, dur, start), job-loss (dur, start), "
            "new-emi (amount, dur, start), rent-hike (amount, start), lifestyle-up (pct, start), "
            "medical (amount, month), income-boost (amount, pct, bonus, dur, start). Return JSON only."
        )
        url = cfg.llm_base_url.rstrip("/") + "/chat/completions"
        with httpx.Client(timeout=6.0) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {cfg.llm_api_key}", "Content-Type": "application/json"},
                json={
                    "model": cfg.llm_model,
                    "temperature": 0,
                    "max_tokens": 220,
                    "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": text}],
                },
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"].strip()
            content = re.sub(r"^```(?:json)?|```$", "", content, flags=re.MULTILINE).strip()
            data = json.loads(content)
            shocks = data.get("shocks") or []
            if shocks:
                return {"name": data.get("name") or text[:48], "shocks": shocks, "parser": "llm"}
    except Exception as exc:
        logger.warning("Optional LLM scenario parse failed (%s); using deterministic parser.", exc)
    return None


def parse_natural_language_scenario(text: str) -> dict[str, Any]:
    """Parse natural-language scenario descriptions into MoneyMirror scenario payloads."""
    llm_res = _llm_parse_scenario(text)
    if llm_res:
        shocks = llm_res["shocks"]
        if len(shocks) == 1:
            return {
                "name": llm_res["name"],
                "scenario_type": shocks[0]["scenario_type"],
                "params": shocks[0].get("params", {}),
                "parser": "llm",
            }
        return {
            "name": llm_res["name"],
            "scenario_type": "combined",
            "params": {"shocks": shocks},
            "parser": "llm",
        }

    s = text.lower()
    shocks: list[dict[str, Any]] = []
    num_pat = r"(?:₹|rs\.?\s*)?(\d[\d,]*(?:\.\d+)?[kl]?)"

    # 1. New EMI
    emi_m = re.search(rf"{num_pat}\s*(?:/mo|per month|monthly)?\s*emi|emi\s*(?:of\s*)?{num_pat}", s)
    if emi_m:
        amt = _parse_amount(emi_m.group(1) or emi_m.group(2))
        dur_m = re.search(r"for\s*(\d+)\s*mo", s)
        shocks.append({
            "scenario_type": "new-emi",
            "params": {"amount": round(amt), "dur": int(dur_m.group(1)) if dur_m else 12, "start": 1},
        })

    # 2. Rent hike
    rent_m = re.search(rf"rent\s*(?:increases?|hike|up|rises?)?\s*(?:by\s*)?{num_pat}|(\d+)\s*%\s*rent", s)
    if rent_m:
        if rent_m.group(2):
            shocks.append({"scenario_type": "rent-hike", "params": {"pct": float(rent_m.group(2)), "start": 1}})
        elif rent_m.group(1):
            shocks.append({"scenario_type": "rent-hike", "params": {"amount": round(_parse_amount(rent_m.group(1))), "start": 1}})

    # 3. Medical bill
    med_m = re.search(rf"{num_pat}\s*(?:medical|hospital|emergency)|(?:medical|hospital)\s*(?:bill|expense)?\s*(?:of\s*)?{num_pat}", s)
    if med_m:
        amt = _parse_amount(med_m.group(1) or med_m.group(2))
        mo_m = re.search(r"(?:in\s*)?month\s*(\d+)", s)
        shocks.append({
            "scenario_type": "medical",
            "params": {"amount": round(amt), "month": int(mo_m.group(1)) if mo_m else 3},
        })

    # 4. Salary cut
    cut_m = re.search(r"(\d+)\s*%\s*(?:salary|pay)\s*cut|(?:salary|pay)\s*cut\s*(?:of\s*)?(\d+)\s*%", s)
    if cut_m:
        pct = float(cut_m.group(1) or cut_m.group(2))
        dur_m = re.search(r"for\s*(\d+)\s*mo", s)
        shocks.append({
            "scenario_type": "salary-cut",
            "params": {"cut": pct, "dur": int(dur_m.group(1)) if dur_m else 6, "start": 1},
        })

    # 5. Job loss
    job_m = re.search(r"(\d+)\s*[-\s]?month\s*(?:job\s*loss|layoff|no\s*income)|(?:job\s*loss|layoff)\s*(?:for\s*)?(\d+)\s*mo", s)
    if job_m:
        dur = int(job_m.group(1) or job_m.group(2))
        shocks.append({"scenario_type": "job-loss", "params": {"dur": dur, "start": 1}})

    # 6. Income boost / raise / freelance
    boost_m = re.search(
        rf"{num_pat}\s*(?:/mo|per month|monthly)?\s*(?:raise|salary hike|bonus|freelance|extra income|salary increase)"
        rf"|(?:raise|salary hike|bonus|freelance|extra income|salary increase)\s*(?:of\s*)?{num_pat}"
        rf"|(\d+)\s*%\s*(?:raise|hike|salary increase)",
        s,
    )
    if boost_m and not cut_m:
        if boost_m.group(3):
            shocks.append({"scenario_type": "income-boost", "params": {"pct": float(boost_m.group(3)), "start": 1, "dur": 12}})
        elif boost_m.group(1) or boost_m.group(2):
            amt_raw = boost_m.group(1) or boost_m.group(2)
            shocks.append({"scenario_type": "income-boost", "params": {"amount": round(_parse_amount(amt_raw)), "start": 1, "dur": 12}})

    if not shocks:
        raise ValueError("Could not recognize a scenario from that sentence. Try mentioning an EMI, rent increase, salary cut, job loss, medical bill, or raise.")

    if len(shocks) == 1:
        return {
            "name": text.strip()[:60],
            "scenario_type": shocks[0]["scenario_type"],
            "params": shocks[0]["params"],
            "parser": "deterministic",
        }
    return {
        "name": f"Combined ({len(shocks)} shocks)",
        "scenario_type": "combined",
        "params": {"shocks": shocks},
        "parser": "deterministic",
    }
