"""
pgvector-backed Personal Finance Explainer (RAG).

Uses PostgreSQL + pgvector cosine distance (<=>) when running on Postgres,
and transparently falls back to exact Python cosine similarity on SQLite.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Any

from sqlalchemy.orm import Session

from config import get_settings
from database import EMBEDDING_DIM, HAS_PGVECTOR, FinancialProfile, KnowledgeChunk, SimulationRun, User
from simulation import build_profile_dict, calc_metrics, simulate_timeline

logger = logging.getLogger("money_mirror.explainer")

# Semantic concept clusters mapped into dimensions [0..31]; dims [32..63] carry hashed token n-grams.
_CONCEPT_CLUSTERS: tuple[tuple[int, frozenset[str]], ...] = (
    (0, frozenset({"emi", "emis", "loan", "loans", "debt", "dti", "installment", "credit", "interest", "borrow"})),
    (4, frozenset({"emergency", "runway", "buffer", "cushion", "reserve", "reserves", "liquidity", "liquid", "savings"})),
    (8, frozenset({"job", "layoff", "unemployment", "salary", "income", "cut", "pay", "paycheck", "loss", "retrenchment"})),
    (12, frozenset({"rent", "pg", "housing", "landlord", "lease", "hike", "fixed", "utilities", "bills"})),
    (16, frozenset({"goal", "goals", "milestone", "laptop", "education", "travel", "target", "afford", "buy", "purchase"})),
    (20, frozenset({"medical", "hospital", "health", "insurance", "claim", "emergency", "doctor", "shock"})),
    (24, frozenset({"dining", "shopping", "lifestyle", "variable", "discretionary", "spend", "spending", "subscriptions", "nudge"})),
    (28, frozenset({"compound", "compounding", "growth", "conservative", "moderate", "aggressive", "return", "sip", "invest", "surplus"})),
)

KNOWLEDGE_BASE: tuple[dict[str, Any], ...] = (
    {
        "slug": "emergency-runway",
        "title": "Emergency Fund & Safety Runway",
        "category": "liquidity",
        "tags": ["emergency", "runway", "buffer", "savings"],
        "content": (
            "Safety runway measures how many months your liquid savings last above your minimum comfort floor "
            "if income stops or shocks hit. In India, aim for 3 to 6 months of total monthly expenses in liquid "
            "savings or sweep-in FDs before locking cash into illiquid assets. Under 2 months is high risk."
        ),
    },
    {
        "slug": "dti-emi-guardrails",
        "title": "Debt-to-Income (DTI) & EMI Guardrails",
        "category": "debt",
        "tags": ["emi", "debt", "dti", "loan"],
        "content": (
            "Debt-to-Income (DTI) is total monthly EMIs divided by take-home income. Keep total EMIs below 35-40% "
            "of monthly income; crossing 50% leaves almost zero margin for rent hikes or medical shocks. "
            "Before adding a new gadget or vehicle EMI, verify your post-EMI runway stays above 3 months."
        ),
    },
    {
        "slug": "job-loss-survival",
        "title": "Job Loss & Income Shock Survival",
        "category": "stress-test",
        "tags": ["job-loss", "income", "layoff", "runway"],
        "content": (
            "During a 2-to-4 month job transition, fixed commitments (rent + EMIs + utilities) dictate your burn rate. "
            "Pausing discretionary dining and shopping immediately extends runway, whereas high fixed EMIs cannot be "
            "paused without hurting credit score."
        ),
    },
    {
        "slug": "salary-cut-triage",
        "title": "Handling Temporary Salary Cuts",
        "category": "stress-test",
        "tags": ["salary-cut", "income", "cashflow"],
        "content": (
            "A 20-30% temporary salary cut often flips positive monthly cash flow into a deficit. "
            "Bridge the gap by trimming variable expenses by 10-20% first, deferring non-urgent milestone goals, "
            "and avoiding new short-term BNPL or personal loans."
        ),
    },
    {
        "slug": "rent-housing-ratio",
        "title": "Rent & Fixed Cost Discipline",
        "category": "fixed-costs",
        "tags": ["rent", "pg", "housing", "hike"],
        "content": (
            "Keep rent and housing utilities around 25-35% of take-home pay. Annual 8-10% rent hikes compound silently "
            "over multi-year horizons, reducing monthly surplus and delaying milestone goals unless income grows alongside."
        ),
    },
    {
        "slug": "discretionary-leakage",
        "title": "Discretionary Spend & The 10% Nudge",
        "category": "cashflow",
        "tags": ["dining", "shopping", "lifestyle", "variable"],
        "content": (
            "Variable lifestyle categories (dining, shopping, cabs, subscriptions) are the fastest lever to improve "
            "savings rate. Trimming discretionary spending by just 10% compounds via monthly interest and often adds "
            "multiple weeks or months to your safety runway over 12 months."
        ),
    },
    {
        "slug": "goal-funding-buffer",
        "title": "Funding Goals Without Breaking Your Floor",
        "category": "goals",
        "tags": ["goal", "milestone", "target", "savings"],
        "content": (
            "A milestone goal is only safely achieved when your projected balance covers both the goal payout AND "
            "your minimum comfortable balance floor. Never drain your emergency buffer to buy a depreciating gadget "
            "ahead of schedule."
        ),
    },
    {
        "slug": "medical-shock-buffer",
        "title": "Medical Emergencies & Insurance Shield",
        "category": "protection",
        "tags": ["medical", "hospital", "insurance", "shock"],
        "content": (
            "A single ₹50,000-₹1,00,000 hospital bill deducts directly from liquid savings and eliminates future "
            "compound interest on that capital. Separate health insurance reduces tail-risk and protects emergency cash."
        ),
    },
    {
        "slug": "interest-growth-modes",
        "title": "Conservative vs Moderate vs Aggressive Modes",
        "category": "modeling",
        "tags": ["conservative", "moderate", "aggressive", "growth", "interest"],
        "content": (
            "Conservative mode models 4% annual savings yield with a +10% inflation/variable expense buffer. "
            "Moderate uses 8% annual return with standard costs. Aggressive assumes 12% growth and -5% tighter variable "
            "spending — useful for upside testing, not guaranteed returns."
        ),
    },
)


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def embed_text(text: str) -> list[float]:
    """Produce a deterministic L2-normalized 64-dim embedding for financial queries."""
    vec = [0.0] * EMBEDDING_DIM
    tokens = _tokenize(text)
    if not tokens:
        vec[0] = 1.0
        return vec

    for tok in tokens:
        for base_dim, vocab in _CONCEPT_CLUSTERS:
            if tok in vocab:
                vec[base_dim] += 2.0
                vec[base_dim + 1] += 1.2
        h = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = 32 + (h[0] % 32)
        sign = 1.0 if (h[1] & 1) == 0 else -1.0
        vec[idx] += sign * 0.8

    for a, b in zip(tokens, tokens[1:]):
        bigram = f"{a}_{b}"
        h = hashlib.sha256(bigram.encode("utf-8")).digest()
        idx = 32 + (h[0] % 32)
        sign = 1.0 if (h[1] & 1) == 0 else -1.0
        vec[idx] += sign * 0.5

    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        vec[0] = 1.0
        return vec
    return [round(v / norm, 6) for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def ensure_knowledge_base(db: Session) -> None:
    """Idempotently seed curated financial knowledge chunks with embeddings."""
    existing_slugs = {row[0] for row in db.query(KnowledgeChunk.slug).all()}
    added = False
    for item in KNOWLEDGE_BASE:
        if item["slug"] in existing_slugs:
            continue
        rich_text = f"{item['title']}. {' '.join(item['tags'])}. {item['content']}"
        chunk = KnowledgeChunk(
            slug=item["slug"],
            title=item["title"],
            category=item["category"],
            content=item["content"],
            tags=list(item["tags"]),
            embedding=embed_text(rich_text),
        )
        db.add(chunk)
        added = True
    if added:
        db.commit()


def retrieve_relevant_chunks(db: Session, query: str, top_k: int = 3) -> tuple[list[dict[str, Any]], str]:
    """Return top-k relevant knowledge chunks and the backend used ('pgvector' or 'python-cosine')."""
    ensure_knowledge_base(db)
    q_vec = embed_text(query)

    dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect_name == "postgresql" and HAS_PGVECTOR and hasattr(KnowledgeChunk.embedding, "cosine_distance"):
        try:
            dist_expr = KnowledgeChunk.embedding.cosine_distance(q_vec).label("distance")
            rows = db.query(KnowledgeChunk, dist_expr).order_by(dist_expr.asc()).limit(top_k).all()
            results = []
            for chunk, dist in rows:
                sim = max(0.0, min(1.0, 1.0 - float(dist)))
                results.append(
                    {
                        "slug": chunk.slug,
                        "title": chunk.title,
                        "category": chunk.category,
                        "content": chunk.content,
                        "score": round(sim, 3),
                    }
                )
            return results, "pgvector"
        except Exception as exc:
            logger.warning("pgvector query failed (%s); falling back to python cosine.", exc)

    chunks = db.query(KnowledgeChunk).all()
    scored = []
    for chunk in chunks:
        emb = list(chunk.embedding) if chunk.embedding is not None else []
        sim = cosine_similarity(q_vec, emb)
        scored.append(
            {
                "slug": chunk.slug,
                "title": chunk.title,
                "category": chunk.category,
                "content": chunk.content,
                "score": round(max(0.0, sim), 3),
            }
        )
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k], "python-cosine"


def _extract_metrics_snapshot(
    profile: FinancialProfile | None,
    latest_run: SimulationRun | None,
) -> dict[str, Any] | None:
    if latest_run and isinstance(latest_run.result, dict):
        res = latest_run.result
        prof = res.get("profile") or {}
        bm = (res.get("baseline") or {}).get("metrics") or {}
        if prof and bm:
            return {
                "income": round(float(prof.get("income", 0))),
                "total_expenses": round(float(prof.get("total_expenses", 0))),
                "savings": round(float(prof.get("savings", 0))),
                "monthly_cashflow": bm.get("monthly_cashflow", 0),
                "runway": bm.get("runway", 0),
                "dti": bm.get("dti", 0),
                "emergency_fund_ratio": bm.get("emergency_fund_ratio", 0),
                "risk_level": bm.get("risk_level", "unknown"),
                "safety_gap_amount": bm.get("safety_gap_amount", 0),
            }
    if profile and (profile.income or profile.savings):
        prof = build_profile_dict(profile)
        bals, _ = simulate_timeline(prof, None, profile.horizon_months or 12, "moderate")
        bm = calc_metrics(prof, bals)
        return {
            "income": round(float(prof.get("income", 0))),
            "total_expenses": round(float(prof.get("total_expenses", 0))),
            "savings": round(float(prof.get("savings", 0))),
            "monthly_cashflow": bm.get("monthly_cashflow", 0),
            "runway": bm.get("runway", 0),
            "dti": bm.get("dti", 0),
            "emergency_fund_ratio": bm.get("emergency_fund_ratio", 0),
            "risk_level": bm.get("risk_level", "unknown"),
            "safety_gap_amount": bm.get("safety_gap_amount", 0),
        }
    return None


def _synthesize_with_llm(question: str, sources: list[dict[str, Any]], snapshot: dict[str, Any] | None) -> str | None:
    cfg = get_settings()
    if not cfg.llm_api_key:
        return None
    try:
        import httpx

        context_lines = "\n".join(f"- [{s['title']}]: {s['content']}" for s in sources)
        metrics_str = (
            f"User metrics: income ₹{snapshot['income']:,}, expenses ₹{snapshot['total_expenses']:,}, "
            f"monthly cashflow ₹{snapshot['monthly_cashflow']:,}, runway {snapshot['runway']} mo, "
            f"DTI {snapshot['dti']*100:.1f}%, EF ratio {snapshot['emergency_fund_ratio']}x, "
            f"risk {snapshot['risk_level']}."
            if snapshot
            else "No financial profile saved yet."
        )
        payload = {
            "model": cfg.llm_model,
            "temperature": 0.2,
            "max_tokens": 260,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are Money Mirror's financial twin explainer. Answer concisely in 3-4 sentences "
                        "using INR (₹), grounded strictly in the provided knowledge snippets and user metrics."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Question: {question}\n\n{metrics_str}\n\nRetrieved Context:\n{context_lines}",
                },
            ],
        }
        url = cfg.llm_base_url.rstrip("/") + "/chat/completions"
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {cfg.llm_api_key}", "Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"].strip()
    except Exception as exc:
        logger.warning("Optional LLM synthesis failed (%s); using deterministic RAG response.", exc)
        return None


def _build_deterministic_answer(
    question: str,
    sources: list[dict[str, Any]],
    snapshot: dict[str, Any] | None,
) -> str:
    fmt = lambda n: f"₹{abs(int(n)):,}"
    parts: list[str] = []
    if snapshot:
        cf = snapshot["monthly_cashflow"]
        cf_text = f"+{fmt(cf)}/mo surplus" if cf >= 0 else f"-{fmt(cf)}/mo deficit"
        parts.append(
            f"On your current twin profile (income {fmt(snapshot['income'])}, expenses {fmt(snapshot['total_expenses'])}, "
            f"{cf_text}), your safety runway is {snapshot['runway']} months with a "
            f"{snapshot['emergency_fund_ratio']:.1f}× emergency fund and {snapshot['dti'] * 100:.0f}% DTI "
            f"({snapshot['risk_level'].upper()} risk)."
        )
        if snapshot["safety_gap_amount"] > 0:
            parts.append(
                f"You currently have a safety buffer shortfall of {fmt(snapshot['safety_gap_amount'])}."
            )
    else:
        parts.append("Save your financial profile in Settings to personalize this guidance with your live cash-flow numbers.")

    if sources:
        top = sources[0]
        parts.append(f"Relevant guidance ({top['title']}): {top['content']}")
        if len(sources) > 1:
            parts.append(f"Also keep in mind ({sources[1]['title']}): {sources[1]['content']}")
    return " ".join(parts)


def explain_finances(
    db: Session,
    user: User,
    question: str,
    top_k: int = 3,
) -> dict[str, Any]:
    """Run vector retrieval + metric grounding to answer a user's financial question."""
    profile = db.query(FinancialProfile).filter(FinancialProfile.user_id == user.id).first()
    latest_run = (
        db.query(SimulationRun)
        .filter(SimulationRun.user_id == user.id)
        .order_by(SimulationRun.created_at.desc())
        .first()
    )
    snapshot = _extract_metrics_snapshot(profile, latest_run)

    # Enrich semantic query with user's active risk signals so retrieval stays context-aware
    enriched_query = question
    if snapshot:
        signals = []
        if snapshot["dti"] > 0.35:
            signals.append("emi debt dti")
        if snapshot["emergency_fund_ratio"] < 3.0:
            signals.append("emergency runway buffer")
        if snapshot["monthly_cashflow"] < 0:
            signals.append("deficit spending variable")
        if signals:
            enriched_query = f"{question} {' '.join(signals)}"

    sources, backend = retrieve_relevant_chunks(db, enriched_query, top_k=top_k)
    llm_answer = _synthesize_with_llm(question, sources, snapshot)
    answer = llm_answer if llm_answer else _build_deterministic_answer(question, sources, snapshot)

    return {
        "question": question,
        "answer": answer,
        "sources": sources,
        "metrics_snapshot": snapshot,
        "retrieval_backend": backend,
        "llm_used": bool(llm_answer),
    }
