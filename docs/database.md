# MoneyMirror Database Architecture (`PostgreSQL + pgvector` / `SQLite`)

MoneyMirror uses SQLAlchemy 2.0 ORM ([database.py](../database.py)) targeting **Amazon RDS PostgreSQL 16 (`pgvector`)** in production/Docker Compose and **SQLite** for zero-setup local development and in-memory pytest integration tests.

---

## 1. Entity-Relationship Diagram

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
        float rent
        float utilities
        float insurance
        float subscriptions
        float food
        float transport
        float dining
        float shopping
        float misc
        json emis
        int horizon_months
        float safety_target
        datetime updated_at
    }

    SCENARIOS {
        int id PK
        int user_id FK
        string name
        string scenario_type
        json params
        boolean is_active
        datetime created_at
    }

    GOALS {
        int id PK
        int user_id FK
        string name
        float target_amount
        int target_months
        string category
        boolean is_active
        datetime created_at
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
        json tags
        vector_64 embedding
        datetime created_at
    }
```

---

## 2. Tables, Constraints, and Indexes

| Table | Primary Key | Foreign Keys / Cascade | Indexes |
|---|---|---|---|
| `users` | `id` | — | `users.id`, unique `users.email` |
| `financial_profiles` | `id` | `user_id -> users.id` (`cascade="all, delete"`) | `ix_profiles_user_id (user_id)` |
| `scenarios` | `id` | `user_id -> users.id` (`cascade="all, delete"`) | `ix_scenarios_user_active (user_id, is_active)` |
| `goals` | `id` | `user_id -> users.id` (`cascade="all, delete"`) | `ix_goals_user_active (user_id, is_active)` |
| `simulation_runs` | `id` | `user_id -> users.id` (`cascade="all, delete"`) | `ix_sim_runs_user_created (user_id, created_at)` |
| `knowledge_chunks` | `id` | — | `knowledge_chunks.id`, unique `knowledge_chunks.slug` |

### Why These Indexes Exist
- **`ix_scenarios_user_active` & `ix_goals_user_active`**: Every simulation and list query filters `WHERE user_id = ? AND is_active = true` (soft deletes). Composite `(user_id, is_active)` indexes allow index-only / index-range scans per user without scanning archived rows.
- **`ix_sim_runs_user_created`**: `GET /api/simulations` orders by `created_at DESC` with `LIMIT/OFFSET` pagination (`ORDER BY created_at DESC LIMIT 10 OFFSET 0`). Indexing `(user_id, created_at)` avoids a full per-user sort as simulation history grows.
- **When indexes hurt**: Each additional index adds write amplification on `INSERT/UPDATE` and consumes B-tree buffer pages; MoneyMirror is read-heavy on profiles/scenarios/history relative to writes, making these targeted composite indexes net positive.

---

## 3. Why PostgreSQL + `pgvector`

1. **ACID integrity + JSON flexibility**: Financial profiles store structured scalar columns alongside variable-length `emis` arrays, scenario `params`, and immutable `SimulationRun` snapshots (`profile_snapshot`, `result`).
2. **Unified relational + vector store**: `pgvector` (`Vector(64)`) stores financial knowledge embeddings inside the same RDS PostgreSQL 16 instance, enabling cosine distance search (`embedding <=> :query_vec`) without maintaining a separate vector database.
3. **Resilient fallback**: On SQLite (local dev / pytest), `KnowledgeChunk.embedding` falls back to a JSON array and `explainer.py` computes exact Python cosine similarity.

---

## 4. Query Examples & `EXPLAIN ANALYZE` Verification

Once connected to PostgreSQL (via `docker compose up` or Amazon RDS), run these to verify index usage and capture query-plan screenshots:

```sql
-- 1. Paginated simulation history (uses ix_sim_runs_user_created)
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, scenario_ids, result, created_at
FROM simulation_runs
WHERE user_id = 1
ORDER BY created_at DESC
LIMIT 10 OFFSET 0;

-- 2. Active scenarios lookup (uses ix_scenarios_user_active)
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, name, scenario_type, params
FROM scenarios
WHERE user_id = 1 AND is_active = true;

-- 3. pgvector semantic similarity search (cosine distance <=>)
EXPLAIN (ANALYZE, BUFFERS)
SELECT slug, title, 1 - (embedding <=> '[0.1, ...]'::vector) AS score
FROM knowledge_chunks
ORDER BY embedding <=> '[0.1, ...]'::vector ASC
LIMIT 3;
```

*(Tip: Once `knowledge_chunks` scales beyond thousands of rows, add an `ivfflat` or `hnsw` index: `CREATE INDEX ix_knowledge_hnsw ON knowledge_chunks USING hnsw (embedding vector_cosine_ops);`.)*

---

## 5. Migrations, Pooling, Transactions & Backups

- **Schema Initialization & Migrations**: Versioned schema migrations live in [alembic/](../alembic/versions/0001_initial_schema.py) (`alembic upgrade head`, supporting PostgreSQL `pgvector` and SQLite batch mode; `alembic stamp head` for existing databases). Application startup also calls `init_db()` in [database.py](../database.py), which fails fast on database errors in `production` (`MM_ENV=production`) while retaining local SQLite fallback in `development`.
- **Connection Pooling & Health**: Non-SQLite engines enable `pool_pre_ping=True` to transparently recycle stale RDS TCP connections after failovers or idle timeouts.
- **Transactions & Isolation**: PostgreSQL defaults to `READ COMMITTED`. Each request uses a scoped SQLAlchemy `Session` via `get_db()` dependency (`try / yield / finally: db.close()`).
- **Backups & Encryption**: Amazon RDS PostgreSQL 16 in [infra/terraform/rds.tf](../infra/terraform/rds.tf) is deployed in private subnets (`publicly_accessible = false`) with `storage_encrypted = true` (gp3) and automated daily backups (`backup_retention_period = 1` for Free Tier; increase to 7–30 days for paid production).
