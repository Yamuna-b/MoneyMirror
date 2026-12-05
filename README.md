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

Built for salaried professionals and students who want to evaluate financial commitments (new loans, rent increases, career breaks, or major purchases) before committing, without sharing bank credentials or SMS/UPI transaction feeds.

[Live Demo (Hugging Face)](https://yamunabalamurugan-moneymirror.hf.space/) · [Interactive API Docs (Swagger)](https://yamunabalamurugan-moneymirror.hf.space/docs) · [Database Architecture](docs/database.md) · [REST API Reference](docs/api.md) · [System Design & Interview Guide](docs/system-design-and-interview.md)

[![CI/CD Pipeline](https://github.com/Yamuna-b/MoneyMirror/actions/workflows/deploy.yml/badge.svg)](https://github.com/Yamuna-b/MoneyMirror/actions/workflows/deploy.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=flat-square&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791?style=flat-square&logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-Caching%20%26%20Rate%20Limit-DC382D?style=flat-square&logo=redis&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-AWS%20IaC-7B42BC?style=flat-square&logo=terraform&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-26%20passing-success?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)

---

## Core Capabilities

- **Financial Digital Twin**: Captures monthly take-home pay, liquid savings, minimum comfort floor, fixed commitments, variable expenses, and multiple active EMIs.
- **Deterministic Cash-Flow Engine**: Projects month-by-month balances across 6–60 month horizons under Conservative (`4%` yield, `+10%` variable buffer), Moderate (`8%` yield, `1.0x` variable), and Aggressive (`12%` yield, `-5%` variable) modes.
- **Dual Runway Metrics**: Separates **Baseline Safety Runway** (months above comfort floor with income continuing) from **Income-Stop Runway** (months liquid reserves above the floor last if income becomes zero, plus exact breach month).
- **What-If & Combined Stress Testing**: Models 8 scenario types (`salary-cut`, `job-loss`, `new-emi`, `rent-hike`, `lifestyle-up`, `medical`, `income-boost`, and `combined` multi-shock stacks) plus natural-language scenario parsing (`POST /api/scenarios/parse`).
- **Decision Planner**: Computes safe (`DTI <= 40%`) and caution (`DTI <= 50%`) EMI ceilings, emergency-fund completion timelines, reverse goal savings requirements, and relocation rent comparisons.
- **Milestone Goals**: Evaluates whether planned targets can be funded at maturity without breaching the user's comfort floor, storing immutable point-in-time `SimulationRun` snapshots for history replay.
- **pgvector RAG Financial Explainer**: Retrieves curated financial guardrails via PostgreSQL `pgvector` cosine distance (`<=>`) with Python cosine fallback on SQLite, grounding responses in the user's live simulation metrics (with optional OpenAI-compatible LLM synthesis).

---

## Architecture

```mermaid
flowchart TD
    U[Browser / SPA] -->|HTTPS| EDGE[ALB / Optional CloudFront + S3]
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

### Simulation & Domain Model

```text
Next month balance:  B(t+1) = B(t) + B(t) * r + Income(t) - Expenses(t)
Debt-to-Income:      DTI = Total Monthly EMIs / Total Monthly Income
Emergency Coverage:  EF Ratio = Current Liquid Savings / Normal Monthly Expenses
Income-Stop Runway:  (Current Liquid Savings - Minimum Comfort Floor) / Normal Monthly Expenses
```

### Module Structure

| File / Directory | Responsibility |
|---|---|
| `main.py` | FastAPI application factory, CORS/security headers, `X-Request-ID` structured JSON logging, `/health`, `/metrics` |
| `routes.py` | Thin HTTP handlers, response caching (`X-Cache`), rate limiting, and persistence orchestration |
| `schemas.py` | Pydantic v2 request/response schemas and field validation |
| `auth_utils.py` | Password strength validation, `bcrypt` hashing (12 rounds), and `HS256` JWT issuance (`jti` claims) |
| `deps.py` | Scoped SQLAlchemy session dependency (`get_db`) and JWT + Redis revocation check (`get_current_user`) |
| `cache.py` | Redis client wrapper, O(1) per-user cache-version invalidation, rate limiter, token blocklist, memory fallback |
| `database.py` | SQLAlchemy models, composite indexes, `pgvector` extension initialization, and SQLite fallback |
| `simulation.py` | Pure Python cash-flow simulator, baseline & income-stop metrics, goal deductions, insights, and advice |
| `planner.py` | Pure Python EMI affordability checker, emergency-fund builder, reverse goal planner, relocation, NL parser |
| `explainer.py` | Deterministic 64-dim embeddings, `pgvector` `<=>` cosine retrieval, grounded RAG + optional LLM synthesis |
| `config.py` | Environment-driven configuration, production secret guardrails, risk band thresholds |
| `money_mirror_app.html` | Single-page Warm Paper Ledger UI with Chart.js timelines |
| `infra/terraform/` | Modular AWS IaC: VPC, NAT, ALB, ECS Fargate, ECR, RDS PostgreSQL 16, ElastiCache, S3, CloudFront, Secrets Manager |
| `tests/` | Unit, integration, caching, RAG, and planner tests (26 test cases) |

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

Full index definitions, constraints, `EXPLAIN (ANALYZE, BUFFERS)` query plans, connection pooling, and migration notes are documented in [`docs/database.md`](docs/database.md).

---

## API Overview

Full request/response payloads, validation error formats (`422`), rate-limit behavior (`429`), and authentication lifecycle are documented in [`docs/api.md`](docs/api.md).

| Area | Method | Endpoint | Description |
|---|---|---|---|
| Observability | `GET` | `/health` | Database, dialect, Redis connectivity, and cache backend status |
| Observability | `GET` | `/metrics` | Prometheus OpenMetrics HTTP request and cache hit/miss counters |
| Authentication | `POST` | `/api/auth/register` | Register account, initialize profile, and issue JWT |
| Authentication | `POST` | `/api/auth/login` | Authenticate credentials and issue JWT |
| Authentication | `POST` | `/api/auth/logout` | Revoke active JWT `jti` in Redis until natural expiration |
| Authentication | `GET` | `/api/auth/me` | Return authenticated user identity |
| Profile | `GET` / `PUT` | `/api/profile` | Read or update financial profile (invalidates user cache) |
| Scenarios | `GET` / `POST` | `/api/scenarios` | List or create stress, positive, or combined scenarios |
| Scenarios | `PUT` / `DELETE` | `/api/scenarios/{sid}` | Update or archive (`is_active=false`) a scenario |
| Scenarios | `GET` | `/api/scenarios/templates` | Return cached scenario templates |
| Scenarios | `POST` | `/api/scenarios/parse` | Parse natural-language prompt into structured scenario payload |
| Goals | `GET` / `POST` | `/api/goals` | List or create milestone financial goals |
| Goals | `PUT` / `DELETE` | `/api/goals/{gid}` | Update or archive a milestone goal |
| Simulation | `POST` | `/api/simulate` | Run baseline + selected scenarios (+ optional combined stress) |
| Decision Planner | `POST` | `/api/plan/analyze` | Run EMI affordability, EF builder, reverse goal, and rent comparison |
| RAG Explainer | `GET` | `/api/explain/topics` | List curated financial knowledge-base topics |
| RAG Explainer | `POST` | `/api/explain` | Retrieve top-k knowledge chunks and generate grounded explanation |
| History | `GET` | `/api/simulations` | Paginated simulation history (`limit`, `offset`) |
| History | `GET` | `/api/simulations/{run_id}` | Retrieve cached point-in-time simulation snapshot |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+, FastAPI, Pydantic v2, Uvicorn |
| Security & Auth | JWT (`python-jose`), `bcrypt` (12 rounds), Redis token blocklist & rate limiting |
| Database | SQLAlchemy 2.0, SQLite (local dev), Amazon RDS PostgreSQL 16 + `pgvector` (prod) |
| Caching | Redis (`redis-py`) / Amazon ElastiCache Redis 7 with in-memory TTL fallback |
| AI / Retrieval | `pgvector` cosine similarity + 64-dim deterministic embeddings (+ optional LLM API) |
| Frontend | Zero-build HTML5/CSS3/JS SPA, Chart.js 4.4.0 |
| Observability | `X-Request-ID` structured JSON logs, `/health`, Prometheus `/metrics`, AWS CloudWatch |
| Testing & Linting | `pytest`, `pytest-cov`, FastAPI `TestClient`, `ruff` |
| Infrastructure & CI/CD | Docker, Docker Compose, Terraform (AWS), GitHub Actions, Hugging Face Spaces |

---

## Local Setup

### 1. Run with Python & SQLite (Zero External Dependencies)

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

Access:
- Application UI: `http://localhost:8000`
- Swagger API Docs: `http://localhost:8000/docs`
- Health & Metrics: `http://localhost:8000/health` and `http://localhost:8000/metrics`

Optional demo accounts can be seeded locally via `python seed_data.py` (`demo.user1@moneymirror.com` / `Demo@1234`, `demo.user2@moneymirror.com` / `Demo@5678`), or created directly in the UI using **Create account** + **Load Sample Case**.

### 2. Run Full Stack with Docker Compose (`PostgreSQL pgvector` + `Redis` + `FastAPI`)

```bash
docker compose up --build
```

Verify `GET http://localhost:8000/health` reports `"dialect": "postgresql"` and `"redis": "connected"`.

---

## Environment Variables

Copy `.env.example` to `.env` for local overrides:

| Variable | Default | Description |
|---|---|---|
| `MM_ENV` | `development` | `development` or `production` (`production` requires `MM_SECRET_KEY` >= 32 chars) |
| `MM_SECRET_KEY` | dev secret | HS256 JWT signing secret (auto-generated in AWS Secrets Manager by Terraform) |
| `MM_DATABASE_URL` | `sqlite:///./money_mirror.db` | SQLite or PostgreSQL connection string (`postgresql+psycopg2://...`) |
| `MM_REDIS_URL` | `""` | Redis URL (`redis://host:6379/0`); falls back to in-memory TTL store if empty |
| `MM_CACHE_TTL_SECONDS` | `300` | Cache TTL for simulation and RAG responses |
| `MM_RATE_LIMIT_PER_MINUTE` | `60` | Fixed-window request cap per user/IP |
| `MM_CORS_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Comma-separated allowed origins |
| `MM_LLM_API_KEY` | `""` | Optional OpenAI-compatible API key for RAG narrative synthesis |
| `MM_LLM_MODEL` | `gpt-4o-mini` | Model name used when `MM_LLM_API_KEY` is configured |
| `MM_LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible base URL |

---

## Testing & CI/CD

Run the test suite locally:
```bash
pytest -v
```

Run with coverage (requires `pytest-cov`):
```bash
pytest -v --cov=. --cov-report=term-missing
```

GitHub Actions (`.github/workflows/deploy.yml`) runs on every push and pull request to `main`:
1. `test`: `ruff check --select E9,F63,F7,F82 .` and `pytest -v --cov=. --cov-report=term-missing` across 26 unit and integration tests.
2. `terraform-validate`: `terraform fmt -check -recursive`, `terraform init -backend=false`, and `terraform validate` on `infra/terraform/`.
3. `deploy-huggingface`: Auto-deploys `main` to Hugging Face Spaces when `HF_TOKEN` is configured.
4. `deploy-aws-ecs`: Builds and pushes the Docker image to Amazon ECR, triggers an ECS Fargate rollout, and syncs S3/CloudFront when `vars.AWS_DEPLOY_ENABLED == 'true'`.

---

## Production Deployment (AWS + Terraform)

The `infra/terraform/` module provisions a two-AZ VPC, NAT Gateway, Application Load Balancer, ECS Fargate service with CPU auto-scaling, Amazon ECR, RDS PostgreSQL 16 (`pgvector`), ElastiCache Redis 7.1, Amazon S3 (plus optional CloudFront via `enable_cloudfront`), AWS Secrets Manager, IAM least-privilege roles, and CloudWatch Logs/Insights.

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan -out tfplan
terraform apply tfplan
```

Detailed ECR image push, ECS rollout, verification, and `terraform destroy` instructions are in [`infra/terraform/README.md`](infra/terraform/README.md).

---

## Screenshots

Engineering and product proof screenshots are organized under [`docs/screenshots/`](docs/screenshots/) (see capture checklist in [`docs/system-design-and-interview.md`](docs/system-design-and-interview.md)):

- `01-dashboard-overview.png` — Baseline vs. Income-Stop Runway, risk score, expense split, and balance projection
- `03-simulation-result.png` — What-if scenarios, natural-language parser, and combined stress matrix
- `05-decision-planner.png` — EMI affordability, emergency-fund builder, reverse goal math, and relocation comparison
- `06-fastapi-swagger.png` — Auto-generated OpenAPI documentation
- `14-pytest-passing.png` — Automated test suite and coverage report
- `17-github-actions-pipeline.png` — CI/CD workflow run
- `24-terraform-apply.png` — AWS infrastructure provisioning via Terraform
- `26-cloudwatch-dashboard.png` — CloudWatch metrics and structured request logs

---

## Known Limitations & Future Work

- **Known limitations**: Projections are deterministic (point estimates rather than Monte Carlo distributions); schema creation currently uses `Base.metadata.create_all` rather than Alembic migrations; authentication uses 7-day JWTs with Redis revocation on logout rather than short-lived access tokens with rotating refresh tokens; CloudFront creation requires AWS account verification on new accounts (`enable_cloudfront = false` by default).
- **Planned improvements**: Alembic DDL migrations, Monte Carlo p10/p50/p90 cash-flow bands, rotating HTTP-only refresh tokens, SQS asynchronous simulation workers for large batch workloads, and published `k6`/`locust` latency benchmarks.

---

## Disclaimer & License

MoneyMirror is an educational financial planning and scenario-simulation tool. All outputs depend on user-supplied inputs and configured assumptions and do not constitute regulated financial, investment, tax, or credit advice.

Licensed under the [MIT License](LICENSE).
