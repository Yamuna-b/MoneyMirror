"""
Environment-driven settings. Copy .env.example to .env and adjust.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from functools import lru_cache

_DEV_SECRET = "money-mirror-dev-secret-change-in-production"


def _f(key: str, default: float) -> float:
    v = os.getenv(key)
    if v is None or v.strip() == "":
        return default
    return float(v)


def _i(key: str, default: int) -> int:
    v = os.getenv(key)
    if v is None or v.strip() == "":
        return default
    return int(v)


def _origins(key: str, default: str) -> tuple[str, ...]:
    raw = os.getenv(key, default).strip()
    if raw == "*":
        return ("*",)
    return tuple(o.strip() for o in raw.split(",") if o.strip())


@dataclass(frozen=True)
class Settings:
    """Opinionated defaults: 12-month horizon, 6-month emergency-fund target, clear risk bands."""

    environment: str
    secret_key: str
    database_url: str
    redis_url: str
    cache_ttl_seconds: int
    rate_limit_per_minute: int
    guest_ttl_hours: int
    access_token_expire_minutes: int
    cors_origins: tuple[str, ...]

    default_horizon_months: int
    safety_target_months: float
    default_min_balance: float

    # Risk classification (aligned with common personal-finance guidance)
    ef_months_high: float
    ef_months_caution: float
    dti_high: float
    dti_caution: float
    runway_months_high: int
    runway_months_caution: int

    # Advice / copy
    ef_months_recommended_min: float

    history_default_limit: int
    history_max_limit: int

    # Optional LLM synthesis for pgvector RAG explainer
    llm_api_key: str
    llm_model: str
    llm_base_url: str

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    env = os.getenv("MM_ENV", "development").strip().lower()
    secret = os.getenv("MM_SECRET_KEY", _DEV_SECRET)

    if env == "production":
        if secret == _DEV_SECRET or len(secret) < 32:
            print(
                "FATAL: Set MM_SECRET_KEY to a random string of at least 32 characters when MM_ENV=production.",
                file=sys.stderr,
            )
            sys.exit(1)

    return Settings(
        environment=env,
        secret_key=secret,
        database_url=os.getenv("MM_DATABASE_URL", "sqlite:///./money_mirror.db"),
        redis_url=os.getenv("MM_REDIS_URL", "").strip(),
        cache_ttl_seconds=_i("MM_CACHE_TTL_SECONDS", 300),
        rate_limit_per_minute=_i("MM_RATE_LIMIT_PER_MINUTE", 60),
        guest_ttl_hours=_i("MM_GUEST_TTL_HOURS", 24),
        access_token_expire_minutes=_i("MM_ACCESS_TOKEN_MINUTES", 60 * 24 * 7),
        cors_origins=_origins("MM_CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000"),
        default_horizon_months=_i("MM_DEFAULT_HORIZON_MONTHS", 12),
        safety_target_months=_f("MM_SAFETY_TARGET_MONTHS", 6.0),
        default_min_balance=_f("MM_DEFAULT_MIN_BALANCE", 10_000.0),
        ef_months_high=_f("MM_EF_MONTHS_HIGH", 3.0),
        ef_months_caution=_f("MM_EF_MONTHS_CAUTION", 6.0),
        dti_high=_f("MM_DTI_HIGH", 0.50),
        dti_caution=_f("MM_DTI_CAUTION", 0.40),
        runway_months_high=_i("MM_RUNWAY_MONTHS_HIGH", 2),
        runway_months_caution=_i("MM_RUNWAY_MONTHS_CAUTION", 4),
        ef_months_recommended_min=_f("MM_EF_RECOMMENDED_MIN", 3.0),
        history_default_limit=_i("MM_HISTORY_DEFAULT_LIMIT", 10),
        history_max_limit=_i("MM_HISTORY_MAX_LIMIT", 50),
        llm_api_key=os.getenv("MM_LLM_API_KEY", "").strip(),
        llm_model=os.getenv("MM_LLM_MODEL", "gpt-4o-mini").strip(),
        llm_base_url=os.getenv("MM_LLM_BASE_URL", "https://api.openai.com/v1").strip(),
    )


def clear_settings_cache() -> None:
    get_settings.cache_clear()
