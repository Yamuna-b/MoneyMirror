"""
Redis caching, rate limiting, and JWT revocation with graceful in-memory fallback.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from typing import Any

from config import get_settings

logger = logging.getLogger("money_mirror.cache")

try:
    import redis as _redis_lib  # type: ignore
except ImportError:  # pragma: no cover - optional in minimal local envs
    _redis_lib = None


class InMemoryBackend:
    """Thread-safe TTL key-value store used when Redis is not configured or unreachable."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, tuple[str, float | None]] = {}

    def _prune_if_expired(self, key: str) -> None:
        entry = self._data.get(key)
        if entry is not None and entry[1] is not None and time.monotonic() >= entry[1]:
            del self._data[key]

    def get(self, key: str) -> str | None:
        with self._lock:
            self._prune_if_expired(key)
            entry = self._data.get(key)
            return entry[0] if entry is not None else None

    def setex(self, key: str, ttl: int, value: str) -> None:
        with self._lock:
            expires_at = time.monotonic() + ttl if ttl > 0 else None
            self._data[key] = (value, expires_at)

    def delete(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)

    def incr(self, key: str) -> int:
        with self._lock:
            self._prune_if_expired(key)
            entry = self._data.get(key)
            current = int(entry[0]) if entry is not None else 0
            expires_at = entry[1] if entry is not None else None
            new_val = current + 1
            self._data[key] = (str(new_val), expires_at)
            return new_val

    def expire(self, key: str, ttl: int) -> None:
        with self._lock:
            entry = self._data.get(key)
            if entry is not None:
                self._data[key] = (entry[0], time.monotonic() + ttl)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


_fallback_store = InMemoryBackend()
_redis_client: Any = None
_redis_init_url: str | None = None


def _get_redis_client() -> Any:
    """Return a configured Redis client or None if disabled/unavailable."""
    global _redis_client, _redis_init_url
    cfg = get_settings()
    if not cfg.redis_url or _redis_lib is None:
        return None
    if _redis_client is None or _redis_init_url != cfg.redis_url:
        _redis_client = _redis_lib.Redis.from_url(
            cfg.redis_url,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
            retry_on_timeout=False,
        )
        _redis_init_url = cfg.redis_url
    return _redis_client


def reset_cache_state() -> None:
    """Reset cached Redis client and in-memory fallback (primarily for tests)."""
    global _redis_client, _redis_init_url
    _redis_client = None
    _redis_init_url = None
    _fallback_store.clear()


def make_cache_key(namespace: str, *parts: Any) -> str:
    """Build a short deterministic cache key from structured parts."""
    serialized = json.dumps(parts, sort_keys=True, default=str, separators=(",", ":"))
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:24]
    return f"mm:{namespace}:{digest}"


def _with_backend(op_name: str, redis_fn, fallback_fn):
    client = _get_redis_client()
    if client is not None:
        try:
            return redis_fn(client)
        except Exception as exc:
            logger.warning("Redis %s failed (%s); falling back to memory.", op_name, exc)
    return fallback_fn(_fallback_store)


def cache_get_json(key: str) -> Any | None:
    raw = _with_backend("get", lambda c: c.get(key), lambda f: f.get(key))
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def cache_set_json(key: str, value: Any, ttl: int | None = None) -> None:
    effective_ttl = ttl if ttl is not None else get_settings().cache_ttl_seconds
    payload = json.dumps(value, default=str)
    _with_backend(
        "setex",
        lambda c: c.setex(key, effective_ttl, payload),
        lambda f: f.setex(key, effective_ttl, payload),
    )


def cache_delete(key: str) -> None:
    _with_backend("delete", lambda c: c.delete(key), lambda f: f.delete(key))


def get_user_cache_version(user_id: int) -> int:
    key = f"mm:user_ver:{user_id}"
    raw = _with_backend("get", lambda c: c.get(key), lambda f: f.get(key))
    try:
        return int(raw) if raw is not None else 1
    except ValueError:
        return 1


def bump_user_cache_version(user_id: int) -> int:
    """O(1) per-user cache busting when profile, scenarios, or goals change."""
    key = f"mm:user_ver:{user_id}"
    return int(_with_backend("incr", lambda c: c.incr(key), lambda f: f.incr(key)))


def revoke_token(token_id: str, ttl_seconds: int) -> None:
    ttl = max(1, int(ttl_seconds))
    key = f"mm:revoked:{token_id}"
    _with_backend(
        "setex",
        lambda c: c.setex(key, ttl, "1"),
        lambda f: f.setex(key, ttl, "1"),
    )


def is_token_revoked(token_id: str) -> bool:
    key = f"mm:revoked:{token_id}"
    val = _with_backend("get", lambda c: c.get(key), lambda f: f.get(key))
    return val is not None


def check_rate_limit(
    scope: str,
    identifier: str,
    limit: int | None = None,
    window_seconds: int = 60,
) -> tuple[bool, int]:
    """Fixed-window rate limiter. Returns (allowed, remaining)."""
    max_reqs = limit if limit is not None else get_settings().rate_limit_per_minute
    if max_reqs <= 0:
        return True, 0
    bucket = int(time.time() // window_seconds)
    key = f"mm:rl:{scope}:{identifier}:{bucket}"

    def _redis_step(c) -> int:
        count = int(c.incr(key))
        if count == 1:
            c.expire(key, window_seconds)
        return count

    def _mem_step(f: InMemoryBackend) -> int:
        count = f.incr(key)
        if count == 1:
            f.expire(key, window_seconds)
        return count

    count = int(_with_backend("rate_limit", _redis_step, _mem_step))
    remaining = max(0, max_reqs - count)
    return count <= max_reqs, remaining


def redis_health() -> dict[str, str]:
    """Report live Redis connectivity for /health."""
    cfg = get_settings()
    if not cfg.redis_url:
        return {"status": "disabled", "backend": "in-memory-fallback"}
    if _redis_lib is None:
        return {"status": "error: redis package not installed", "backend": "in-memory-fallback"}
    try:
        client = _get_redis_client()
        if client is not None and client.ping():
            return {"status": "connected", "backend": "redis"}
        return {"status": "error: ping failed", "backend": "in-memory-fallback"}
    except Exception as exc:
        return {"status": f"error: {exc}", "backend": "in-memory-fallback"}
