---
title: MoneyMirror
emoji: 🪞
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# MoneyMirror

**Deterministic personal cash-flow simulator and financial stress-testing platform for modeling how income, expenses, EMIs, milestone goals, and unexpected shocks affect future savings.**

Built for salaried professionals and students who want to test financial decisions—such as taking a new EMI, absorbing a rent increase, or handling a temporary income interruption—without linking bank accounts or sharing transaction feeds.

[![CI/CD Pipeline](https://github.com/Yamuna-b/MoneyMirror/actions/workflows/deploy.yml/badge.svg)](https://github.com/Yamuna-b/MoneyMirror/actions/workflows/deploy.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=flat-square&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791?style=flat-square&logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-Caching%20%26%20Rate%20Limit-DC382D?style=flat-square&logo=redis&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-AWS%20IaC-7B42BC?style=flat-square&logo=terraform&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-32%20passing-success?style=flat-square)
![Coverage](https://img.shields.io/badge/Coverage-80%25-success?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)

---

## Live Deployments & Documentation

| Environment | Stack | URLs |
|---|---|---|
| **AWS Production** *(active while Terraform stack is up)* | ECS Fargate, ALB, RDS PostgreSQL 16 (`pgvector`), ElastiCache Redis 7, Secrets Manager, CloudWatch | [App](http://moneymirror-prod-alb-2116618089.ap-south-1.elb.amazonaws.com/) · [Swagger](http://moneymirror-prod-alb-2116618089.ap-south-1.elb.amazonaws.com/docs) · [Health](http://moneymirror-prod-alb-2116618089.ap-south-1.elb.amazonaws.com/health) |
| **Hugging Face Demo** *(always-on)* | Docker Space, SQLite, in-memory cache fallback | [App](https://yamunabalamurugan-moneymirror.hf.space/) · [Swagger](https://yamunabalamurugan-moneymirror.hf.space/docs) · [Health](https://yamunabalamurugan-moneymirror.hf.space/health) |

- **Database Architecture & Query Plans**: [`docs/database.md`](docs/database.md)
- **REST API Reference & Error Contracts**: [`docs/api.md`](docs/api.md)
- **AWS Terraform Deployment Guide**: [`infra/terraform/README.md`](infra/terraform/README.md)
- **System Design (1M Users) & Interview Prep**: [`docs/system-design-and-interview.md`](docs/system-design-and-interview.md)

---

## Core Capabilities

- **Financial Digital Twin**: Models monthly salary, other income, liquid savings, minimum comfort floor, fixed commitments, variable spending, and multiple active EMIs.
- **Deterministic Simulation Engine**: Projects month-by-month balances across 6–60 month horizons under Conservative (`4%` yield, `+10%` variable buffer), Moderate (`8%` yield, `1.0x` variable), and Aggressive (`12%` yield, `-5%` variable) modes.
- **Dual Runway Metrics**: Separates **Baseline Safety Runway** (months above comfort floor with income continuing) from **Income-Stop Runway** (months liquid reserves above the floor last if income drops to zero, plus exact breach month).
- **What-If & Combined Stress Testing**: Supports 8 scenario types (`salary-cut`, `job-loss`, `new-emi`, `rent-hike`, `lifestyle-up`, `medical`, `income-boost`, and `combined` multi-shock arrays) plus natural-language parsing (`POST /api/scenarios/parse`).
- **Decision Planner (`POST /api/plan/analyze`)**: Computes safe (`DTI <= 40%`) and caution (`DTI <= 50%`) EMI ceilings across modes, emergency-fund build timelines, reverse goal savings requirements, and relocation rent comparisons.
- **Milestone Goals & Snapshots**: Evaluates whether target goals can be funded on time without breaching the safety floor and persists immutable `SimulationRun` snapshots for history replay.
- **pgvector RAG Financial Explainer (`POST /api/explain`)**: Retrieves financial guardrails via PostgreSQL `pgvector` cosine distance (`<=>`) with Python cosine fallback on SQLite, grounding responses in the user's live simulation metrics (with optional OpenAI-compatible LLM synthesis).
- **Redis Caching, Rate Limiting & JWT Revocation**: Caches simulation and RAG payloads with O(1) per-user version invalidation (`X-Cache: HIT|MISS`), enforces fixed-window rate limits (`429`), and revokes logged-out JWT `jti` claims (`POST /api/auth/logout`).

---

## Architecture

```mermaid
flowchart TD
    U[Browser / Warm Paper Ledger SPA] -->|HTTP / HTTPS| EDGE[ALB / Hugging Face Edge]
    EDGE --> API[FastAPI ASGI App on ECS Fargate / Docker]

    API --> MW[Middleware: CORS, Security Headers, X-Request-ID, Metrics]
    MW --> AUTH[JWT Auth + bcrypt + Redis Token Revocation]
    MW --> ROUTES[REST API Routes]

    ROUTES --> CACHE[Redis Cache & Fixed-Window Rate Limiter]
    ROUTES --> SIM[simulation.py: Cash-Flow & Risk Engine]
    ROUTES --> PLAN[planner.py: Affordability & NL Parser]
    ROUTES --> RAG[explainer.py: pgvector RAG]
    ROUTES --> ORM[SQLAlchemy 2.0 ORM]

    ORM --> DB[(RDS PostgreSQL 16 + pgvector / SQLite Dev)]
    CACHE --> REDIS[(ElastiCache Redis 7 / In-Memory Fallback)]
    MW --> OBS[CloudWatch Logs & Container Insights / Prometheus /metrics]
```

### Core Formulas

```text
Next month balance:  B(t+1) = B(t) + B(t) * r + Income(t) - Expenses(t)
Debt-to-Income:      DTI = Total Monthly EMIs / Total Monthly Income
Emergency Coverage:  EF Ratio = Current Liquid Savings / Normal Monthly Expenses
Income-Stop Runway:  (Current Liquid Savings - Minimum Comfort Floor) / Normal Monthly Expenses
```

### Module Responsibilities

| Path | Responsibility |
|---|---|
| `main.py` | FastAPI app factory, CORS & security headers, `X-Request-ID` JSON access logging, `/health`, `/metrics` |
| `routes.py` | Thin HTTP handlers, response caching (`X-Cache`), rate limiting, and DB orchestration |
| `schemas.py` | Pydantic v2 request/response validation schemas |
| `auth_utils.py` | Password rules, `bcrypt` hashing (12 rounds), and `HS256` JWT issuance (`jti` claims) |
| `deps.py` | Scoped SQLAlchemy session (`get_db`) and JWT + Redis revocation check (`get_current_user`) |
| `cache.py` | Redis client wrapper, O(1) per-user cache-version invalidation, rate limiter, token blocklist, memory fallback |
| `database.py` | SQLAlchemy models, composite indexes, `pgvector` init, prod fail-fast & dev SQLite fallback |
| `simulation.py` | Pure Python cash-flow simulator, baseline & income-stop metrics, goal deductions, insights, advice |
| `planner.py` | Pure Python EMI affordability, emergency-fund builder, reverse goal math, relocation check, NL parser |
| `explainer.py` | 64-dim deterministic embeddings, `pgvector` `<=>` cosine retrieval, grounded RAG + optional LLM API |
| `config.py` | Environment-driven configuration, production secret guardrails, risk band thresholds |
| `money_mirror_app.html` | Zero-build Warm Paper Ledger SPA and Chart.js visualizations |
| `infra/terraform/` | Modular AWS IaC (VPC, NAT, ALB, ECS Fargate, ECR, RDS PostgreSQL 16, ElastiCache, S3, Secrets Manager) |
| `tests/` | Unit, integration, caching, RAG, guest-demo, migration, and planner tests (32 test cases, 80% app coverage) |
| `alembic/` | Versioned database migrations (`alembic upgrade head`, PostgreSQL `pgvector` & SQLite batch support) |

---

## Database Schema

```mermaid
erDiagram
    USERS ||--|| FINANCIAL_PROFILES : owns
    USERS ||--o{ SCENARIOS : creates
    USERS ||--o{ GOALS : creates
    USERS ||--o{ SIMULATION_RUNS : generates

    USERS {
        int id PK
        string email UK
        string name
        string hashed_pw
        datetime created_at
    }

    FINANCIAL_PROFILES {
        int id PK
        int user_id FK
        float income
        float other_income
        float savings
        float min_balance
        json emis
        int horizon_months
        float safety_target
    }

    SCENARIOS {
        int id PK
        int user_id FK
        string name
        string scenario_type
        json params
        boolean is_active
    }

    GOALS {
        int id PK
        int user_id FK
        string name
        float target_amount
        int target_months
        string category
        boolean is_active
    }

    SIMULATION_RUNS {
        int id PK
        int user_id FK
        json profile_snapshot
        json scenario_ids
        json result
        datetime created_at
    }

    KNOWLEDGE_CHUNKS {
        int id PK
        string slug UK
        string title
        string category
        string content
        vector embedding
    }
```

Details on composite indexes (`ix_profiles_user_id`, `ix_scenarios_user_active`, `ix_goals_user_active`, `ix_sim_runs_user_created`), `EXPLAIN (ANALYZE, BUFFERS)` query plans, pooling, and backups are in [`docs/database.md`](docs/database.md).

---

## REST API Overview

Full request/response examples, validation (`422`) and rate-limit (`429`) formats, pagination, and auth lifecycle are in [`docs/api.md`](docs/api.md).

| Area | Method | Endpoint | Description |
|---|---|---|---|
| Observability | `GET` | `/health` | Database, dialect, Redis connectivity, and cache backend status |
| Observability | `GET` | `/metrics` | Prometheus OpenMetrics HTTP request and cache hit/miss counters |
| Authentication | `POST` | `/api/auth/register` | Register user, initialize profile, and issue JWT |
| Authentication | `POST` | `/api/auth/login` | Authenticate credentials and issue JWT |
| Authentication | `POST` | `/api/auth/demo` | Provision an isolated pre-seeded guest ledger without sign-up |
| Authentication | `POST` | `/api/auth/logout` | Revoke active JWT `jti` in Redis until natural expiration |
| Authentication | `GET` | `/api/auth/me` | Return authenticated user identity |
| Profile | `GET` / `PUT` | `/api/profile` | Read or update financial profile (invalidates user cache) |
| Scenarios | `GET` / `POST` | `/api/scenarios` | List or create stress, positive, or combined scenarios |
| Scenarios | `PUT` / `DELETE` | `/api/scenarios/{sid}` | Update or archive (`is_active=false`) a scenario |
| Scenarios | `GET` | `/api/scenarios/templates` | Return cached quick-add templates |
| Scenarios | `POST` | `/api/scenarios/parse` | Parse plain-English description into scenario payload |
| Goals | `GET` / `POST` | `/api/goals` | List or create milestone financial goals |
| Goals | `PUT` / `DELETE` | `/api/goals/{gid}` | Update or archive a milestone goal |
| Simulation | `POST` | `/api/simulate` | Run baseline + selected scenarios (+ optional combined stress) |
| Decision Planner | `POST` | `/api/plan/analyze` | Run EMI affordability, EF builder, reverse goal, and rent comparison |
| RAG Explainer | `GET` | `/api/explain/topics` | List curated personal-finance knowledge topics |
| RAG Explainer | `POST` | `/api/explain` | Retrieve top-k knowledge chunks via vector search + grounded explanation |
| History | `GET` | `/api/simulations` | Paginated simulation history (`limit`, `offset`) |
| History | `GET` | `/api/simulations/{run_id}` | Retrieve cached point-in-time simulation snapshot |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+, FastAPI, Pydantic v2, Uvicorn |
| Security & Auth | JWT (`python-jose`), `bcrypt` (12 rounds), Redis token blocklist & rate limiting |
| Database | SQLAlchemy 2.0, SQLite (dev), Amazon RDS PostgreSQL 16 + `pgvector` (prod) |
| Caching | Redis (`redis-py`) / Amazon ElastiCache Redis 7 with in-memory TTL fallback |
| AI / Retrieval | `pgvector` cosine distance (`<=>`) + 64-dim deterministic embeddings (+ optional LLM API) |
| Frontend | Zero-build HTML5/CSS3/JS SPA, Chart.js 4.4.0 |
| Observability | `X-Request-ID` JSON logs, `/health`, Prometheus `/metrics`, AWS CloudWatch |
| Testing & Linting | `pytest`, `pytest-cov`, FastAPI `TestClient`, `ruff` |
| Infrastructure & CI/CD | Docker, Docker Compose, Terraform (AWS), GitHub Actions, Hugging Face Spaces |

---

## Local Setup

### Option 1: Python + SQLite (Fastest Local Run)

```bash
git clone https://github.com/Yamuna-b/MoneyMirror.git
cd MoneyMirror
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Start the server:
```powershell
# Windows PowerShell
$env:MM_ENV="development"
uvicorn main:app --reload --port 8000
```
```bash
# macOS / Linux
MM_ENV=development uvicorn main:app --reload --port 8000
```

Open:
- App UI: `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`
- Health & Metrics: `http://localhost:8000/health` and `http://localhost:8000/metrics`

Create an account in the UI and click **Load Sample Case**, or seed local demo users with `python seed_data.py` (`demo.user1@moneymirror.com` / `Demo@1234`, `demo.user2@moneymirror.com` / `Demo@5678`).

### Option 2: Docker Compose (`PostgreSQL pgvector` + `Redis` + `FastAPI`)

```bash
docker compose up --build
```

Verify `GET http://localhost:8000/health` reports `"dialect": "postgresql"` and `"redis": "connected"`.

---

## Environment Variables

Copy `.env.example` to `.env` for local overrides:

| Variable | Default | Description |
|---|---|---|
| `MM_ENV` | `development` | `development` or `production` (`production` enforces `MM_SECRET_KEY` >= 32 chars) |
| `MM_SECRET_KEY` | dev secret | `HS256` JWT signing key (managed by AWS Secrets Manager in Terraform) |
| `MM_DATABASE_URL` | `sqlite:///./money_mirror.db` | SQLite or PostgreSQL connection URL (`postgresql+psycopg2://...`) |
| `MM_REDIS_URL` | `""` | Redis URL (`redis://host:6379/0`); falls back to in-memory TTL store if unset |
| `MM_CACHE_TTL_SECONDS` | `300` | TTL for cached simulation and RAG responses |
| `MM_RATE_LIMIT_PER_MINUTE` | `60` | Fixed-window request cap per user/IP |
| `MM_GUEST_TTL_HOURS` | `24` | Age threshold for automatic cleanup of ephemeral `demo+*` guest ledgers |
| `MM_CORS_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Comma-separated allowed origins |
| `MM_LLM_API_KEY` | `""` | Optional OpenAI-compatible API key for RAG narrative synthesis |
| `MM_LLM_MODEL` | `gpt-4o-mini` | Model name used when `MM_LLM_API_KEY` is set |
| `MM_LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible chat completions base URL |

---

## Testing, Coverage & Benchmarks

Run all **32** unit and integration tests locally (**80%** app-only line coverage across `1,641` statements with `tests/*` omitted via `.coveragerc`):
```bash
pytest -v
```

Run with line coverage:
```bash
pytest -v --cov=. --cov-report=term-missing
```

Run Alembic schema migrations:
```bash
alembic upgrade head
```

### Measured Benchmarks

| Check | Setup | Result |
|---|---|---|
| **Test Suite & App Coverage** | `python -m pytest -v --cov=. --cov-report=term-missing` (`.coveragerc` omits `tests/*`) | **32 passed** (`24.88s`), **80% app-only coverage** (`1,641` stmts: `database.py` 98%, `simulation.py` 87%, `cache.py` 81%, `routes.py` 81%) |
| **Local Locust Cache Load Test** | `POST /api/explain`, `20` headless users (`12s` each), local single worker, rate limit disabled (`823` MISS vs `2,453` HIT) | Cache hits cut **`p95` from `410 ms` to `120 ms`** (`82.5` → `227.6 req/s`, `0` failures) in a **local load test** |
| **Local SQLite N+1 Benchmark** | `15` scenarios on `simulate` & `20` runs × `15` scenarios on `simulations` (`routes.py` batched `IN` query fix) | `POST /api/simulate`: **`19 → 5` SQL queries** (`312.05 ms → 43.69 ms` local `p95`) · `GET /api/simulations`: **`303 → 4` SQL queries** (`6,315.39 ms → 25.05 ms` local `p95`; timings depend on machine) |
| **Live AWS Cache Latency** (`ap-south-1` ALB → ECS + RDS PG 16 + ElastiCache Redis 7, incl. internet RTT) | `POST /api/explain` (`5` MISS vs `15` HIT) | **157.99 ms p95 (`MISS`) → 54.35 ms p95 (`HIT`)** (~2.9× faster p95) |
| **Live AWS Simulate Latency** (cached payload + RDS `SimulationRun` snapshot insert) | `POST /api/simulate` (`5` MISS vs `15` HIT) | **54.23 ms p95 (`MISS`) → 46.07 ms p95 (`HIT`)** |

GitHub Actions (`.github/workflows/deploy.yml`) runs on every push and pull request to `main`:
1. `test`: `ruff check --select E9,F63,F7,F82 .` and `pytest -v --cov=. --cov-report=term-missing`.
2. `terraform-validate`: `terraform fmt -check -recursive`, `terraform init -backend=false`, and `terraform validate` in `infra/terraform/`.
3. `deploy-huggingface`: Pushes `main` to Hugging Face Spaces when `HF_TOKEN` is set.
4. `deploy-aws-ecs`: Authenticates via AWS OIDC (`AWS_ROLE_ARN`), builds and pushes the Docker image to Amazon ECR, rolls out ECS Fargate, and syncs S3/CloudFront when `vars.AWS_DEPLOY_ENABLED == 'true'`.

---

## Production Deployment (AWS + Terraform)

The `infra/terraform/` module provisions a two-AZ VPC, NAT Gateway, Application Load Balancer, ECS Fargate service with CPU auto-scaling, Amazon ECR, RDS PostgreSQL 16 (`pgvector`), ElastiCache Redis 7.1, Amazon S3 (with optional CloudFront via `enable_cloudfront`), AWS Secrets Manager, IAM least-privilege roles, and CloudWatch Logs/Insights.

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan -out tfplan
terraform apply tfplan
```

Full ECR push, ECS deployment, verification, and `terraform destroy` instructions are in [`infra/terraform/README.md`](infra/terraform/README.md).

---

## Known Limitations & Future Work

- **Known limitations**: Projections are deterministic rather than Monte Carlo distributions; authentication uses 7-day JWTs with Redis revocation on logout rather than short-lived access tokens with rotating refresh tokens; CloudFront creation is gated behind `enable_cloudfront = false` until AWS account verification is completed.
- **Planned improvements**: Monte Carlo p10/p50/p90 bands, rotating HTTP-only refresh tokens, SQS async simulation workers for batch workloads, and multi-worker Locust + RDS `EXPLAIN ANALYZE` benchmarks against production Postgres/Redis.

---

## Disclaimer & License

MoneyMirror is an educational financial planning and scenario-simulation tool. Outputs depend on user-supplied inputs and configured assumptions and do not constitute regulated financial, investment, tax, or credit advice.

Licensed under the [MIT License](LICENSE).
