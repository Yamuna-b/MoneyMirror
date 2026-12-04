
<div align="center">

# 🪞 Money Mirror

### Know your money’s future before it happens.

A privacy-first personal financial planning tool for testing how income, expenses, EMIs, goals, and unexpected events may affect future savings.

[Try Money Mirror](https://yamunabalamurugan-moneymirror.hf.space/) ·
[API Documentation](https://yamunabalamurugan-moneymirror.hf.space/docs) ·
[Report an Issue](https://github.com/Yamuna-b/MoneyMirror/issues)

<br />

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.109%2B-009688?style=flat-square&logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00?style=flat-square&logo=sqlalchemy&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Containerized-2496ED?style=flat-square&logo=docker&logoColor=white)
![Testing](https://img.shields.io/badge/Testing-pytest-success?style=flat-square)
![Deployment](https://img.shields.io/badge/Deployment-Hugging%20Face%20Spaces-FFD21E?style=flat-square&logo=huggingface&logoColor=black)

</div>

---

## What is Money Mirror?

<<<<<<< HEAD
Money Mirror is a personal financial digital twin. It creates a structured representation of a user’s monthly income, savings, EMIs, fixed costs, variable expenses, and financial goals.

It helps users explore financial decisions before committing to them:

- What changes if I take a new EMI?
- Can I manage a rent increase?
- How does a temporary salary cut affect my savings?
- What happens if my income stops for a few months?
- Can I fund a goal while keeping a personal safety buffer?

The application simulates these situations month by month and presents projected balances, financial safety metrics, goal feasibility, and risk indicators.

> Money Mirror is an educational planning tool. It does not connect to bank accounts, collect SMS/UPI transactions, provide investment advice, or guarantee financial outcomes.
=======
*   **Backend:** **FastAPI (Python)** — High-performance ASGI framework using Pydantic v2 for data validation and auto-generating OpenAPI documentation.
*   **Frontend:** **Warm Paper Ledger SPA** — Zero-build HTML5/CSS3/JS workspace with tabular monospace metrics and Chart.js cash-flow timelines.
*   **Database:** **SQLAlchemy (ORM) + pgvector** — Uses SQLite for local development and PostgreSQL 16 with `pgvector` in Docker Compose and AWS RDS.
*   **Cache & Auth Security:** **Redis** — Powers simulation/explainer caching (`X-Cache` + O(1) per-user invalidation), fixed-window rate limiting, and JWT logout revocation (`/api/auth/logout`) with graceful in-memory fallback.
*   **AI Explainer (RAG):** **pgvector Cosine Similarity** — `POST /api/explain` retrieves financial guardrails via `<=>` cosine distance (or pure-Python cosine fallback on SQLite) and grounds answers in the user's live simulation metrics (with optional OpenAI-compatible LLM synthesis via `MM_LLM_API_KEY`).
*   **DevOps & IaC:** **Docker Compose, AWS Terraform & GitHub Actions** — Multi-service local stack (`pgvector/pgvector:pg16`, `redis:7-alpine`, FastAPI) and AWS Fargate + ALB + RDS + ElastiCache + ECR Terraform modules in [`infra/terraform/`](infra/terraform/README.md).
>>>>>>> 15ec840 (Add AWS Terraform, Redis caching, pgvector RAG explainer, Decision Planner, and Ledger UI)

---

## From spending history to decision planning

| Traditional expense tracker | Money Mirror |
|---|---|
| “You spent ₹6,000 on food last month.” | “What happens if I add a ₹4,000 EMI next month?” |
| Categorizes previous transactions | Simulates future financial conditions |
| Tracks how money was spent | Shows how a decision may affect future savings |
| Focuses on monthly budgets | Supports income, expense, and goal scenarios |
| May depend on transaction data | Uses user-entered monthly summaries |

### Example

A user earns ₹40,000/month, spends ₹32,000/month, and currently has ₹60,000 in savings.

| Situation | Monthly surplus | Expected effect |
|---|---:|---|
| Current financial plan | ₹8,000 | Savings increase each month |
| Add ₹4,000 EMI | ₹4,000 | Savings increase at a slower rate |
| Add EMI + lose income | −₹36,000 | Savings decline quickly and may cross the safety threshold |

Money Mirror makes these trade-offs visible before the user commits to a new expense or financial goal.

---

## Features

### Financial profile

Create a monthly financial profile with:

- Take-home income and additional income
- Current savings
- Minimum comfortable balance
- Rent/PG and utilities
- Insurance and subscriptions
- Food, transport, dining, shopping, and miscellaneous spending
- Multiple EMIs
- Financial goals
- Simulation horizon from 1 to 5 years

### Scenario planner

Compare the current financial plan against six scenario types:

| Scenario | Effect |
|---|---|
| Salary cut | Reduces income by a selected percentage for a selected duration |
| Job loss | Sets income to zero for a selected duration |
| New EMI | Adds a recurring fixed expense for a selected term |
| Rent hike | Increases rent by a fixed amount or percentage |
| Lifestyle upgrade | Increases variable/discretionary spending |
| Medical expense | Applies a one-time unexpected cost |

### Financial metrics

Each simulation includes:

- **Projected balance** — Month-by-month balance over the selected horizon
- **Safety runway** — Months until the active simulated balance falls below the user’s minimum comfortable balance
- **First risk month** — First projected month where balance crosses below the safety floor
- **Emergency-fund coverage** — Current savings relative to normal monthly expenses
- **Debt-to-income ratio** — Total monthly EMIs relative to total monthly income
- **Savings ratio** — Portion of monthly income remaining after expenses
- **Risk level** — Comfortable, Caution, or High Risk
- **Goal feasibility** — Whether a goal can be funded while preserving the selected minimum balance
- **10% spending nudge** — Potential effect of reducing variable spending by 10%

### Goals and simulation history

- Create goals with a target amount and target month
- Check whether a goal is feasible without falling below the safety floor
- Store point-in-time simulation snapshots
- Review previous simulation runs and compare decisions over time

---

## How it works

```mermaid
flowchart LR
    A[Enter financial profile] --> B[Add goals and scenarios]
    B --> C[Run simulation]
    C --> D[Calculate monthly balances]
    D --> E[Measure risk and goal feasibility]
    E --> F[View charts, insights, and history]
```

### Monthly cash-flow model

Money Mirror projects finances one month at a time.

For each month, the simulator:

1. Starts with the current balance.
2. Adds monthly income.
3. Subtracts recurring costs such as rent, EMIs, bills, and variable spending.
4. Applies selected scenario changes, such as a salary cut or a medical expense.
5. Checks whether the balance remains above the user’s selected minimum comfortable balance.
6. Repeats this calculation for the selected simulation horizon.

### In simple terms

```text
Next month's balance
= Current balance
+ Monthly income
− Monthly expenses
+ Optional savings-growth assumption
```

For example:

```text
Current savings:        ₹60,000
Monthly income:         ₹40,000
Monthly expenses:      −₹32,000
Monthly surplus:         ₹8,000

Projected balance after one month: ₹68,000
```

If the user adds a ₹4,000 monthly EMI:

```text
Current savings:        ₹60,000
Monthly income:         ₹40,000
Monthly expenses:      −₹36,000
Monthly surplus:         ₹4,000

Projected balance after one month: ₹64,000
```

The simulator repeats the calculation for every month, allowing users to compare a baseline plan against changes such as a salary cut, job loss, rent increase, lifestyle change, or medical shock.

### How scenarios affect the simulation

| Scenario | Change applied |
|---|---|
| Salary cut | Income is reduced by a selected percentage for selected months |
| Job loss | Income becomes ₹0 for the selected duration |
| New EMI | A recurring monthly expense is added |
| Rent hike | Rent increases from a selected month onward |
| Lifestyle upgrade | Variable spending increases by a selected percentage |
| Medical expense | A one-time expense is deducted in a selected month |

### Safety metrics in plain language

| Metric | Meaning |
|---|---|
| Safety runway | Months the user remains above the selected safety threshold under the active simulation |
| Emergency-fund coverage | Months of normal expenses covered by current savings |
| EMI-to-income ratio | Portion of monthly income committed to EMIs |
| Savings ratio | Portion of monthly income remaining after expenses |
| First risk month | First month where projected balance falls below the safety threshold |

<details>
<summary><strong>Technical simulation model</strong></summary>

<br />

Internally, Money Mirror uses a deterministic discrete-time cash-flow model:

$$
B_{t+1} = B_t + (B_t \times r) + I_t - E_t
$$

| Term | Meaning |
|---|---|
| `B_t` | Balance at the start of month `t` |
| `r` | Configured monthly growth assumption |
| `I_t` | Monthly income |
| `E_t` | Monthly expenses, including active scenario changes |

For a 30% salary-cut scenario:

$$
I_t = I_{\text{baseline}} \times (1 - 0.30)
$$

For a new recurring EMI:

$$
E_t = E_{\text{baseline}} + \Delta E
$$

Here, `ΔE` is the additional EMI amount. For example, `ΔE = ₹4,000` per month.

The application also calculates:

$$
\text{Debt-to-Income Ratio}
=
\frac{\text{Total Monthly EMI}}{\text{Total Monthly Income}}
$$

$$
\text{Emergency Fund Coverage}
=
\frac{\text{Current Savings}}{\text{Normal Monthly Expenses}}
$$

$$
\text{Savings Ratio}
=
\frac{\text{Monthly Income} - \text{Monthly Expenses}}
{\text{Monthly Income}}
$$

Risk thresholds are configured through environment-backed application settings rather than being hardcoded in API routes.

</details>

---

## Architecture

Money Mirror is implemented as a modular full-stack application.

```mermaid
flowchart TD
    U[Browser] -->|HTML, CSS, JavaScript| API[FastAPI Application]

    API --> AUTH[JWT Authentication<br/>bcrypt Password Hashing]
    API --> VALIDATE[Pydantic Validation]
    API --> ROUTES[REST API Routes]

    ROUTES --> ENGINE[Simulation Engine]
    ROUTES --> ORM[SQLAlchemy ORM]

    ENGINE --> TIMELINE[Cash-flow Timeline]
    ENGINE --> METRICS[Risk Metrics]
    ENGINE --> GOALS[Goal Evaluation]
    ENGINE --> INSIGHTS[Insights and 10% Nudge]

    ORM --> DB[(SQLite / PostgreSQL-Compatible)]

    ENGINE --> RESULTS[Simulation Results]
    RESULTS --> CHARTS[Chart.js Dashboard]
```

### Separation of responsibilities

| Component | Responsibility |
|---|---|
| `main.py` | Application setup, middleware, and startup lifecycle |
| `routes.py` | REST endpoints, request orchestration, and persistence |
| `schemas.py` | Pydantic request and response models |
| `auth_utils.py` | JWT generation/validation and password hashing |
| `deps.py` | Database and authenticated-user dependencies |
| `database.py` | SQLAlchemy models, database engine, and initialization |
| `simulation.py` | Cash-flow simulation, risk metrics, goals, and advice generation |
| `config.py` | Environment-driven settings and risk thresholds |
| `money_mirror_app.html` | Client-side interface and Chart.js dashboard |
| `seed_data.py` | Optional generic demo data for local testing |

The simulation engine is independent of FastAPI and SQLAlchemy. It accepts plain Python data and returns plain Python results, making the financial logic easier to test, reuse, and extend.

---

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI |
| Validation | Pydantic v2 |
| Authentication | JWT using `python-jose`, bcrypt |
| Database access | SQLAlchemy 2.0 |
| Local database | SQLite |
| Optional database configuration | PostgreSQL-compatible URL through `MM_DATABASE_URL` |
| Frontend | Vanilla HTML5, CSS3, JavaScript |
| Charts | Chart.js 4.4.0 |
| Testing | pytest, FastAPI TestClient |
| Containerization | Docker |
| CI/CD | GitHub Actions |
| Hosting | Hugging Face Spaces |

---

## API overview

| Area | Method | Endpoint | Description |
|---|---|---|---|
| Health | `GET` | `/health` | Application and database connectivity status |
| Authentication | `POST` | `/api/auth/register` | Create account and issue JWT |
| Authentication | `POST` | `/api/auth/login` | Authenticate user and issue JWT |
| Authentication | `GET` | `/api/auth/me` | Retrieve current authenticated user |
| Profile | `GET` | `/api/profile` | Retrieve financial profile |
| Profile | `PUT` | `/api/profile` | Create or update financial profile |
| Scenarios | `GET` | `/api/scenarios` | List active scenarios |
| Scenarios | `POST` | `/api/scenarios` | Create a scenario |
| Scenarios | `PUT` | `/api/scenarios/{sid}` | Update a scenario |
| Scenarios | `DELETE` | `/api/scenarios/{sid}` | Archive a scenario |
| Scenarios | `GET` | `/api/scenarios/templates` | Retrieve built-in scenario templates |
| Goals | `GET` | `/api/goals` | List active goals |
| Goals | `POST` | `/api/goals` | Create a goal |
| Goals | `PUT` | `/api/goals/{gid}` | Update a goal |
| Goals | `DELETE` | `/api/goals/{gid}` | Archive a goal |
| Simulation | `POST` | `/api/simulate` | Run baseline and scenario projections |
| History | `GET` | `/api/simulations` | Retrieve paginated simulation history |
| History | `GET` | `/api/simulations/{run_id}` | Retrieve a stored simulation run |

Interactive OpenAPI documentation is available at `/docs` when the application is running.

---

## Data model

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
        decimal income
        decimal other_income
        decimal savings
        decimal min_balance
        decimal rent
        decimal utilities
        json emis
        int horizon_months
        decimal safety_target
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
        decimal target_amount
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
```

Simulation results are stored as point-in-time snapshots. A previous run continues to show the profile and scenario state that produced it, even after a user updates their current profile.

---

## Security and privacy

### Implemented

- Password hashing with bcrypt
- JWT-based authentication
- Authenticated access to user-specific resources
- Password and email validation
- Input validation through Pydantic schemas
- Security response headers
- Soft deletion for scenarios and goals
- No bank credentials, SMS data, raw UPI records, or card transaction ingestion

### Data approach

Money Mirror uses self-entered monthly summary data. It does not request access to:

- Bank accounts
- UPI transaction history
- SMS inboxes
- Credit/debit card activity
- Financial account credentials

This keeps the application focused on decision simulation while reducing unnecessary collection of sensitive information.

---

## Testing

The project includes automated tests for both simulation logic and API workflows.

### Unit tests

The simulation and validation tests cover:

- Baseline cash-flow calculations
- Salary/job-loss impact on safety runway
- Fixed and percentage rent-hike logic
- One-time medical expense scenarios
- Zero-income handling
- Scenario type coverage
- Simulation-mode calculations
- Goal deduction and feasibility
- Password validation rules

### Integration testing

The end-to-end API test covers:

```text
Register
→ Retrieve profile
→ Update profile
→ Create goal
→ Update goal
→ Run simulation
→ Verify goal result
→ Delete goal
→ Verify removal
```

Run tests locally:

```bash
pytest -v
```

---

<<<<<<< HEAD
## Local setup

### Prerequisites

- Python 3.12+
- Git
- Optional: Docker

### Clone the repository

```bash
git clone https://github.com/Yamuna-b/MoneyMirror.git
cd MoneyMirror
```

### Create a virtual environment

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### Install dependencies

```bash
pip install -r requirements.txt
```

### Configure the environment

macOS/Linux:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Minimum local configuration:

```env
MM_ENV=development
MM_SECRET_KEY=replace-with-a-long-random-development-secret
```

Optional PostgreSQL-compatible database configuration:

```env
MM_DATABASE_URL=postgresql+psycopg2://USER:PASSWORD@HOST:5432/DATABASE
```

> Do not commit `.env` files, database files, passwords, tokens, or real database URLs.

### Run the application

```bash
uvicorn main:app --reload --port 8000
```

Open:

```text
Application: http://localhost:8000
API documentation: http://localhost:8000/docs
Health check: http://localhost:8000/health
```

### Seed optional demo data

```bash
python seed_data.py
```

### Run tests

```bash
pytest -v
```

---

## Docker

Build the image:

```bash
docker build -t money-mirror .
```

Run the container:

```bash
docker run \
  --rm \
  -p 7860:7860 \
  -e MM_ENV=development \
  -e MM_SECRET_KEY="replace-with-a-long-random-secret" \
  money-mirror
```

Open:

```text
http://localhost:7860
```

The Docker configuration uses port `7860`, matching the Hugging Face Spaces configuration.

---

## Continuous deployment

GitHub Actions runs the test suite on pushes and pull requests to `main`.

For successful pushes to `main`, the workflow deploys the Docker application to Hugging Face Spaces.

```text
Push / Pull Request
        │
        ▼
Install Python dependencies
        │
        ▼
Run pytest
        │
        ▼
Successful push to main
        │
        ▼
Deploy to Hugging Face Spaces
```

---

## Current scope

Money Mirror is a deterministic, educational financial planning application.

### Included

- Personal financial profiles
- Financial goal planning
- Scenario simulation
- Baseline comparison
- Monthly balance charts
- Financial safety metrics
- Authenticated user accounts
- Simulation history
- Automated tests
- Docker configuration
- CI/CD workflow

### Not included

- Bank, UPI, or SMS transaction syncing
- Credit scoring
- Lending decisions
- Investment recommendations
- Tax planning
- Live market data
- Financial advice or outcome guarantees
- Monte Carlo/probabilistic simulations
- Background simulation workers
- Rate limiting and a full observability stack

---

## Future improvements

- Split savings into liquid cash, emergency reserve, and investable savings
- Apply investment growth assumptions only to investable allocation
- Add Monte Carlo simulations for uncertain variable expenses
- Add p10, p50, and p90 balance outcomes
- Add goal-achievement probability based on sampled outcomes
- Add combined-scenario and sensitivity analysis
- Add Alembic database migrations
- Add production database indexes and fail-fast database configuration
- Add structured logs, metrics, and performance benchmarks
- Add rate limiting, refresh-token rotation, and audit logging
- Modularize the frontend as feature complexity grows
- Run usability studies with intended users

---

## Disclaimer

Money Mirror is an educational financial planning and scenario-simulation tool.

All results depend on user-entered information and configured assumptions. Results are not financial forecasts, guarantees, investment recommendations, tax advice, legal advice, credit decisions, or certified financial advice.

For significant financial decisions, consult a qualified financial professional.

---

<div align="center">

Built for clearer financial decisions through privacy-aware inputs, transparent simulations, and explainable results.

**Know your money’s future before it happens.**

</div>
=======
### 4. Run Full Production Stack Locally (Postgres pgvector + Redis)
```bash
docker compose up --build
```

---

## 🌐 Production Deployment (AWS + Terraform)

See [`infra/terraform/README.md`](infra/terraform/README.md) for provisioning:
- **Frontend**: Amazon S3 + CloudFront (OAC)
- **Backend**: AWS ECS Fargate + Application Load Balancer + Amazon ECR
- **Database**: Amazon RDS PostgreSQL 16 (`pgvector`)
- **Cache**: Amazon ElastiCache Redis 7
- **Secrets & Monitoring**: AWS Secrets Manager, CloudWatch Logs + Container Insights, and Prometheus `/metrics`

Environment variables:
1.  Set `MM_ENV=production`.
2.  Set `MM_SECRET_KEY` (minimum 32 characters, required for security in production).
3.  Inject database connection URL into `MM_DATABASE_URL` and Redis URL into `MM_REDIS_URL`.
>>>>>>> 15ec840 (Add AWS Terraform, Redis caching, pgvector RAG explainer, Decision Planner, and Ledger UI)
