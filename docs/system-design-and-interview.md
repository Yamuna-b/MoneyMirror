# MoneyMirror — Engineering Audit, Resume Proof & FAANG Interview Guide

## 1. Honest Project Audit

### What Exists in the Repo Today
- **Clean Layered Backend**: `main.py` (ASGI app, middleware, `/health`, `/metrics`) → `routes.py` (thin HTTP handlers) → `simulation.py` & `planner.py` (pure Python domain engines) → `database.py` (SQLAlchemy 2.0 ORM) + `cache.py` (Redis) + `explainer.py` (`pgvector` RAG).
- **Auth & Security**: `bcrypt` (12 rounds) password hashing, JWT (`HS256` with `jti`), Redis token revocation on `/api/auth/logout`, fixed-window Redis rate limiting, Pydantic v2 input validation, security headers.
- **Database, Migrations & Vector Search**: Normalized user-owned schema (`users`, `financial_profiles`, `scenarios`, `goals`, `simulation_runs`, `knowledge_chunks`) managed by **Alembic** (`alembic/versions/0001_initial_schema.py`) with composite indexes (`ix_scenarios_user_active`, `ix_goals_user_active`, `ix_sim_runs_user_created`), batched `IN (...)` lookups in `routes.py`, fail-fast DB startup in production, automatic expired guest demo cleanup (`MM_GUEST_TTL_HOURS=24`), and `pgvector` cosine distance `<=>`.
- **Testing & CI/CD**: 32 unit + integration tests (`pytest`, **80% app-only line coverage** with `tests/*` omitted via `.coveragerc`) covering simulation math, cache hits/invalidation, JWT revocation, rate limiting, RAG retrieval, NL scenario parsing, Decision Planner, 1-click guest demo + cleanup, prod DB fail-fast, Alembic `upgrade`/`check`/`downgrade`, and API flows; GitHub Actions runs `ruff` critical lint, `pytest --cov`, `terraform fmt/validate`, HF Space auto-deploy, and opt-in AWS ECR/ECS/S3/CloudFront deploy.
- **Infrastructure as Code**: 11 modular Terraform files in `infra/terraform/` provisioning VPC (2 AZs), NAT Gateway, ALB, ECS Fargate + autoscaling, RDS PostgreSQL 16, ElastiCache Redis 7.1, S3 + optional CloudFront, ECR, Secrets Manager, IAM, and CloudWatch Logs/Insights (47 resources in `terraform.tfstate`).

### Honest Gaps & Next Engineering Upgrades
- **Refresh token rotation**: Currently uses a 7-day access JWT with Redis revocation on logout; production hardening would use short-lived access tokens (15m) + rotating HTTP-only refresh tokens.
- **CloudFront verification**: New AWS accounts require an AWS Support verification ticket before creating CloudFront distributions (`enable_cloudfront = false` by default until verified).
- **Captured & Remaining Benchmarks**: App-only line coverage (**80%**, `32/32` tests), local single-worker Locust cache benchmarks (cache hits cut `POST /api/explain` `p95` from `410 ms` to `120 ms` at `227.6 req/s` with rate limiting disabled), local SQLite N+1 elimination (`303 → 4` SQL queries on `/api/simulations`, `19 → 5` on `/api/simulate`; machine-dependent timings `6,315 ms → 25 ms`), and live AWS ALB probes (`157.99 ms → 54.35 ms` `p95` on `POST /api/explain`) are documented in [README.md](../README.md#measured-benchmarks); PostgreSQL `EXPLAIN ANALYZE` timings against RDS remain a next capture.

---

## 2. Truthful Resume Bullets (Verified Numbers Only)

Use 4–6 bullets depending on whether you're targeting a Backend or Cloud/DevOps role:

1. **Built MoneyMirror**, a privacy-first personal financial simulator (FastAPI, SQLAlchemy, Chart.js) across 26 application endpoints modeling baseline vs. income-stop safety runways, EMIs, milestone goals, and 8 shock types across 6–60 month horizons.
2. **Engineered JWT authentication & authorization** (`bcrypt` 12-round hashing, Pydantic v2 schemas, `jti` token revocation) backed by **Redis** caching (`300s` TTL, O(1) version invalidation cutting live AWS `POST /api/explain` p95 from `157.99 ms` to `54.35 ms`) and fixed-window rate limiting (`60 req/min`).
3. **Designed a 6-table PostgreSQL + `pgvector` schema** (`users`, `financial_profiles`, `scenarios`, `goals`, `simulation_runs`, `knowledge_chunks`) with 4 user/composite indexes and 64-dimensional cosine-distance (`<=>`) RAG retrieval grounded in live simulation metrics.
4. **Provisioned 47 AWS resources via 11 Terraform modules** (VPC, ALB, ECS Fargate with CPU autoscaling, RDS PostgreSQL 16, ElastiCache Redis 7, S3, ECR, Secrets Manager, IAM, CloudWatch Logs) and a local `pgvector` + Redis Docker Compose stack.
5. **Automated quality gates and delivery in GitHub Actions** running `ruff` checks, `terraform fmt/validate`, Alembic schema checks, and **32 unit & FastAPI integration tests** (**80% app-only line coverage**), with automated deployment to Hugging Face Spaces and AWS ECR/ECS.

---

## 3. Six STAR Behavioral Stories

1. **Simulation Engine & Runway Distinction**
   - *S*: Users saw `12+ mo` runway on a positive-cashflow baseline while `Risk = High`, causing confusion against the "if income stops" definition.
   - *T*: Separate ongoing baseline survival from zero-income resilience without breaking existing API contracts.
   - *A*: Added `income_stop_runway` and `income_stop_risk_month` in `simulation.py`, updated baseline explanations, and added the Decision Planner (`planner.py`) for EMI affordability and reverse goal math.
   - *R*: Clear separation of baseline vs. income-stop runway verified by unit and API tests across 8 scenario types.
2. **Database Design & Indexing**
   - *S*: Per-user simulation history and soft-deleted scenarios/goals needed fast retrieval and immutable snapshots.
   - *T*: Model relational ownership while supporting flexible EMI/scenario parameters and historical replay.
   - *A*: Normalized `users` → `financial_profiles`/`scenarios`/`goals`/`simulation_runs`, stored immutable JSON snapshots per run, and added composite indexes `(user_id, is_active)` and `(user_id, created_at)`.
   - *R*: Eliminated stale-history drift when profiles change and avoided full-table scans on paginated history.
3. **JWT Auth & Redis Token Revocation**
   - *S*: Stateless JWTs remain valid after logout until expiration.
   - *T*: Enforce immediate logout invalidation without hitting the database on every token check.
   - *A*: Added a unique `jti` claim to every JWT, implemented `POST /api/auth/logout` to write `mm:revoked:<jti>` to Redis with remaining `exp` TTL, and checked revocation inside `deps.py`.
   - *R*: Logged-out tokens immediately return `401 Token has been revoked`, verified in automated auth integration tests.
4. **Redis Caching & O(1) Invalidation**
   - *S*: Multi-scenario simulations and RAG queries perform repeated computation when users reload dashboards.
   - *T*: Cache deterministic outputs without serving stale projections after profile, scenario, or goal edits.
   - *A*: Implemented per-user monotonic cache versioning (`mm:user_ver:{user_id}` incremented via Redis `INCR` on mutations) and `X-Cache: HIT|MISS` headers, plus fixed-window rate limiting (`429`).
   - *R*: O(1) cache invalidation without expensive `SCAN/KEYS` operations, verified with mock Redis and integration tests.
5. **CI/CD & Dependency Failure Debugging**
   - *S*: GitHub Actions failed on `ubuntu-latest` Python 3.12 (`TypeError` in `fastapi/telemetry/_asgi.py` and `terraform fmt` exit code 3) even though local tests passed.
   - *T*: Isolate the environment mismatch and restore a reliable CI quality gate.
   - *A*: Traced the failure to FastAPI `>=0.136` `NativeTelemetry` colliding with OpenTelemetry `1.46+` and a 1-space alignment mismatch in `rds.tf`; pinned `fastapi>=0.115.0,<0.136.0` and fixed HCL alignment.
   - *R*: Restored green CI across `ruff`, `pytest`, `terraform fmt/validate`, and live Hugging Face Space auto-deploy.
6. **AWS Terraform & Free-Tier Constraint Handling**
   - *S*: Initial `terraform apply` hit AWS Free Tier `backup_retention_period` limits on RDS and new-account CloudFront verification gates.
   - *T*: Keep the AWS stack reproducible and deployable across both new Free Tier and verified production accounts.
   - *A*: Adjusted RDS retention default to 1 day (`rds.tf`) and gated CloudFront behind `var.enable_cloudfront` (`frontend.tf`), keeping VPC, ALB, ECS Fargate, RDS, ElastiCache, S3, and Secrets Manager fully provisioned.
   - *R*: Cleanly modularized 48-resource IaC stack deployable in one `terraform apply`.

---

## 4. System Design: Scaling MoneyMirror to 1 Million Users

- **Traffic Estimate**: 1M total users, ~100k DAU, ~300k–500k simulations/day → ~6–15 req/s average, ~100–150 req/s peak (assuming 10× peak factor).
- **Stateless Compute**: ECS Fargate / EKS tasks behind ALB; horizontal autoscaling on CPU and ALB `RequestCountPerTarget`.
- **Database Tier**: RDS PostgreSQL Primary + Read Replicas (`GET /api/simulations`, `/api/profile`, `/api/explain` routed to read replica). Partition `simulation_runs` by `created_at` range (monthly/quarterly) and archive snapshots older than 12 months to Amazon S3 (`lifecycle_rule` to Glacier) keeping hot DB size small. Use PgBouncer / RDS Proxy to multiplex thousands of Lambda/container connections.
- **Caching & Rate Limiting**: ElastiCache Redis cluster with key-versioned simulation caching (`mm:sim:{user_id}:v{ver}:{hash}`), sliding-window/token-bucket rate limiter per user/IP, and short TTLs (5m) to cap memory footprint.
- **Async Offloading**: Move heavy Monte Carlo / 60-month multi-user batch simulations or LLM-backed RAG explanations to SQS + worker tasks, returning `202 Accepted` + job polling/WebSocket updates.
- **Observability & Failure Handling**: `X-Request-ID` tracing across ALB → FastAPI → DB/Redis, Prometheus `/metrics` + CloudWatch alarms (`5xx > 1%`, `p95 > 500ms`, RDS CPU `> 80%`), circuit breakers/timeouts (`1.5s` Redis timeout falling back gracefully to compute).

---

## 5. Screenshot Capture Checklist (`docs/screenshots/`)

Capture these 8 key screenshots (plus optional extras up to 29) and place them in `docs/screenshots/`:

| # | Filename | What to Show |
|---|---|---|
| 1 | `01-dashboard-overview.png` | Dashboard with Baseline vs. Income-Stop Runway, Risk, Surplus, Expense Split, Timeline |
| 2 | `03-simulation-result.png` | What-If Scenarios with NL parser + Combined Stress curve + Comparative Matrix |
| 3 | `05-decision-planner.png` | Decision Planner showing EMI Affordability, EF Builder, Reverse Goal, Relocation |
| 4 | `06-fastapi-swagger.png` | `/docs` Swagger UI showing endpoints & schemas |
| 5 | `11-database-er-diagram.png` | ER diagram / `EXPLAIN ANALYZE` output |
| 6 | `14-pytest-passing.png` | `pytest -v --cov=.` passing with coverage table |
| 7 | `17-github-actions-pipeline.png` | Green GitHub Actions run (`test`, `terraform-validate`, `deploy-huggingface`) |
| 8 | `24-terraform-apply.png` | `terraform apply` completion + AWS Console / CloudWatch dashboard (`26-cloudwatch-dashboard.png`) |
