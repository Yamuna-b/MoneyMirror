"""
Money Mirror — ASGI application factory.
"""
from __future__ import annotations

import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

import json
import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from starlette.middleware.base import BaseHTTPMiddleware

from cache import redis_health
from config import get_settings
from database import SessionLocal, engine, init_db
from routes import cleanup_expired_guest_accounts, router as api_router
from deps import get_db

logger = logging.getLogger("money_mirror")
logging.basicConfig(level=logging.INFO)


_metrics_lock = threading.Lock()
_http_requests_total: dict[tuple[str, str, int], int] = {}
_http_duration_sum: float = 0.0
_http_duration_count: int = 0
_cache_events_total: dict[str, int] = {"HIT": 0, "MISS": 0}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        path = request.url.path
        xc = response.headers.get("X-Cache")
        if path != "/metrics":
            global _http_duration_sum, _http_duration_count
            with _metrics_lock:
                key = (request.method, path, response.status_code)
                _http_requests_total[key] = _http_requests_total.get(key, 0) + 1
                _http_duration_sum += elapsed
                _http_duration_count += 1
                if xc in _cache_events_total:
                    _cache_events_total[xc] += 1
            logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "request_id": req_id,
                        "method": request.method,
                        "path": path,
                        "status": response.status_code,
                        "latency_ms": round(elapsed * 1000, 2),
                        "cache": xc,
                    }
                )
            )
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        
        # If running inside Hugging Face Spaces, allow framing from Hugging Face domains
        if "SPACE_ID" in os.environ:
            response.headers["Content-Security-Policy"] = "frame-ancestors 'self' https://*.huggingface.co https://huggingface.co"
        else:
            response.headers["X-Frame-Options"] = "DENY"
            
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response


def create_app() -> FastAPI:
    cfg = get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        init_db()
        try:
            with SessionLocal() as db:
                cleanup_expired_guest_accounts(db)
        except Exception as exc:
            logger.warning("Guest cleanup on startup skipped: %s", exc)
        logger.info("Application startup complete.")
        yield

    app = FastAPI(title="Money Mirror API", version="2.1.0", lifespan=lifespan)

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception):
        logger.error(
            f"Unhandled exception during request {request.method} {request.url.path}: {str(exc)}",
            exc_info=True,
        )
        if not cfg.is_production:
            return JSONResponse(status_code=500, content={"detail": str(exc)})
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        logger.warning(
            f"Validation error during request {request.method} {request.url.path}: {exc.errors()}"
        )
        return JSONResponse(status_code=422, content={"detail": exc.errors()})

    allow_credentials = "*" not in cfg.cors_origins
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=allow_credentials,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(SecurityHeadersMiddleware)

    app.include_router(api_router, prefix="/api")


    @app.get("/")
    def serve_frontend():
        base = os.path.dirname(os.path.abspath(__file__))
        frontend_path = os.path.join(base, "money_mirror_app.html")
        if os.path.exists(frontend_path):
            return FileResponse(frontend_path)
        return {"message": "Money Mirror API. Place money_mirror_app.html next to main.py."}

    @app.get("/health")
    def health(db=Depends(get_db)):
        try:
            from sqlalchemy import text
            db.execute(text("SELECT 1"))
            db_status = "connected"
        except Exception as e:
            db_status = f"error: {str(e)}"

        r_health = redis_health()
        overall_ok = "error" not in db_status and not r_health["status"].startswith("error")
        return {
            "status": "ok" if overall_ok else "degraded",
            "service": "Money Mirror API",
            "version": "2.2.0",
            "environment": cfg.environment,
            "database": db_status,
            "dialect": engine.dialect.name,
            "redis": r_health["status"],
            "cache_backend": r_health["backend"],
        }

    @app.get("/metrics", include_in_schema=False)
    def prometheus_metrics():
        lines = [
            "# HELP moneymirror_http_requests_total Total HTTP requests processed",
            "# TYPE moneymirror_http_requests_total counter",
        ]
        with _metrics_lock:
            for (method, path, status), count in sorted(_http_requests_total.items()):
                lines.append(
                    f'moneymirror_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}'
                )
            lines.extend([
                "# HELP moneymirror_http_request_duration_seconds_sum Total HTTP request duration in seconds",
                "# TYPE moneymirror_http_request_duration_seconds_sum counter",
                f"moneymirror_http_request_duration_seconds_sum {_http_duration_sum:.6f}",
                "# HELP moneymirror_http_request_duration_seconds_count Total HTTP request observations",
                "# TYPE moneymirror_http_request_duration_seconds_count counter",
                f"moneymirror_http_request_duration_seconds_count {_http_duration_count}",
                "# HELP moneymirror_cache_events_total Cache hit and miss counts",
                "# TYPE moneymirror_cache_events_total counter",
                f'moneymirror_cache_events_total{{result="hit"}} {_cache_events_total["HIT"]}',
                f'moneymirror_cache_events_total{{result="miss"}} {_cache_events_total["MISS"]}',
            ])
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    return app


app = create_app()
