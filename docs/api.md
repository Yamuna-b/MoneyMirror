# MoneyMirror REST API Specification

Interactive OpenAPI / Swagger docs are auto-generated at **`/docs`** and OpenAPI JSON at **`/openapi.json`**.

---

## 1. Cross-Cutting Headers & Error Contracts

### Response Headers
- `X-Request-ID`: Unique 12-char correlation ID echoed or generated on every HTTP response and logged in JSON access logs.
- `X-Cache`: `HIT` or `MISS` on cached endpoints (`/api/scenarios/templates`, `POST /api/simulate`, `GET /api/simulations/{run_id}`, `POST /api/explain`).
- Security headers: `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, and `X-Frame-Options: DENY` (or Hugging Face `Content-Security-Policy` when `SPACE_ID` is set).

### Standard Error Formats
- **400 Bad Request**: `{"detail": "Target amount must be greater than zero."}`
- **401 Unauthorized**: `{"detail": "Invalid credentials"}` or `{"detail": "Token has been revoked"}`
- **404 Not Found**: `{"detail": "Scenario not found"}`
- **422 Unprocessable Entity** (Pydantic v2 validation):
  ```json
  {
    "detail": [
      {
        "type": "greater_than",
        "loc": ["body", "goal_target_amount"],
        "msg": "Input should be greater than 0",
        "input": 0
      }
    ]
  }
  ```
- **429 Too Many Requests** (Redis fixed-window rate limiter, `MM_RATE_LIMIT_PER_MINUTE`, default `60/min`):
  ```json
  {
    "detail": "Too many requests. Please wait a moment and try again."
  }
  ```

---

## 2. Authentication Flow (`JWT + Redis Revocation`)

1. **Register** (`POST /api/auth/register`): Validates name, email regex, and password (`>=6` chars, at least 1 letter & 1 digit), hashes password with `bcrypt` (12 rounds), initializes an empty `FinancialProfile`, and returns an `HS256` JWT with a unique `jti` claim.
2. **Login** (`POST /api/auth/login`): OAuth2 password form (`username` + `password`), rate-limited by `client_ip:username`.
3. **Authorized requests**: Send `Authorization: Bearer <access_token>`. `deps.py` decodes the JWT and checks Redis (`is_token_revoked(jti)`).
4. **Logout** (`POST /api/auth/logout`): Extracts `jti` and remaining `exp` TTL, storing `mm:revoked:<jti>` in Redis until natural expiration so stolen/logged-out tokens cannot be replayed.

---

## 3. Endpoint Inventory

| Area | Method & Path | Auth | Caching / Rate Limit | Purpose |
|---|---|---|---|---|
| Health | `GET /health` | Public | — | Reports DB (`connected`), dialect, Redis (`connected`/`disabled`), cache backend |
| Metrics | `GET /metrics` | Public | — | Prometheus OpenMetrics counters (`moneymirror_http_requests_total`, cache hits/misses) |
| Auth | `POST /api/auth/register` | Public | Rate-limited | Register user + create empty profile |
| Auth | `POST /api/auth/login` | Public | Rate-limited | Issue JWT (`access_token`) |
| Auth | `POST /api/auth/demo` | Public | Rate-limited | Provision isolated pre-seeded guest ledger without sign-up |
| Auth | `POST /api/auth/logout` | Bearer | — | Revoke current JWT `jti` in Redis |
| Auth | `GET /api/auth/me` | Bearer | — | Return current user metadata |
| Profile | `GET /api/profile` | Bearer | — | Fetch (or auto-initialize) user profile |
| Profile | `PUT /api/profile` | Bearer | Busts user cache | Save income, expenses, EMIs, horizon, safety target |
| Scenarios | `GET /api/scenarios` | Bearer | — | List active (`is_active=True`) scenarios |
| Scenarios | `POST /api/scenarios` | Bearer | Busts user cache | Create stress, positive, or `combined` scenario |
| Scenarios | `PUT /api/scenarios/{sid}` | Bearer | Busts user cache | Update owned scenario |
| Scenarios | `DELETE /api/scenarios/{sid}` | Bearer | Busts user cache | Soft-delete (`is_active=False`) scenario |
| Scenarios | `GET /api/scenarios/templates` | Public | Redis cached (1h) | Built-in quick templates |
| Scenarios | `POST /api/scenarios/parse` | Bearer | — | Parse plain-English prompt into scenario payload |
| Goals | `GET /api/goals` | Bearer | — | List active milestone goals |
| Goals | `POST /api/goals` | Bearer | Busts user cache | Create milestone goal |
| Goals | `PUT /api/goals/{gid}` | Bearer | Busts user cache | Update milestone goal |
| Goals | `DELETE /api/goals/{gid}` | Bearer | Busts user cache | Soft-delete milestone goal |
| Simulate | `POST /api/simulate` | Bearer | Redis cached + Rate-limited | Run baseline + selected scenarios (+ optional `combine_scenarios`) & persist `SimulationRun` |
| Planner | `POST /api/plan/analyze` | Bearer | — | EMI affordability, EF builder, reverse goal math, relocation check |
| Explainer | `GET /api/explain/topics` | Public | — | List RAG knowledge topics |
| Explainer | `POST /api/explain` | Bearer | Redis cached + Rate-limited | Vector similarity retrieval + grounded financial explanation |
| History | `GET /api/simulations` | Bearer | Paginated (`limit`, `offset`) | List user's past simulation runs (`history_default_limit=10`, `max=50`) |
| History | `GET /api/simulations/{run_id}` | Bearer | Redis cached | Fetch stored simulation snapshot |

---

## 4. Sample Request & Response Payloads

### Run Simulation (`POST /api/simulate`)
Request:
```json
{
  "scenario_ids": [1, 2],
  "simulation_mode": "moderate",
  "combine_scenarios": true
}
```
Response (excerpt):
```json
{
  "labels": ["Now", "Jan '27", "..."],
  "baseline": {
    "balances": [80000, 87533, "..."],
    "metrics": {
      "emergency_fund_ratio": 2.11,
      "dti": 0.133,
      "savings_ratio": 0.156,
      "runway": 12,
      "first_risk_month": null,
      "income_stop_runway": 1.6,
      "income_stop_risk_month": 2,
      "risk_level": "high",
      "monthly_cashflow": 7000,
      "safety_target": 6.0,
      "safety_gap_months": 3.89,
      "safety_gap_amount": 148000
    }
  }
}
```

### RAG Financial Explainer (`POST /api/explain`)
Request:
```json
{
  "question": "Can I afford a new EMI loan without hurting my DTI?",
  "top_k": 3
}
```
Response:
```json
{
  "question": "Can I afford a new EMI loan without hurting my DTI?",
  "answer": "On your current twin profile...",
  "sources": [
    {
      "slug": "dti-emi-guardrails",
      "title": "Debt-to-Income (DTI) & EMI Guardrails",
      "category": "debt",
      "content": "...",
      "score": 0.892
    }
  ],
  "metrics_snapshot": { "income": 45000, "dti": 0.133, "runway": 12 },
  "retrieval_backend": "pgvector",
  "llm_used": false,
  "cached": false
}
```
