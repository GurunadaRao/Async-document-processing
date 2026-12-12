# Status

**Phase 3 complete — state machine (`app/services/job_state.py`), audit logging (`app/services/audit.py`), and state-machine tests (`9 passed`) verified against live Postgres (`pgvector/pg17`); ready for Phase 4 (Ingestion), Phase 5 (Dispatch), or Phase 6 (Pipeline).**

Last updated: 2026-12-11

## What exists

| Path | State |
|:--|:--|
| `pyproject.toml`, `uv.lock` | resolved and installed: 90 packages locked, 88 in the venv |
| `Dockerfile` | written, not yet built |
| `docker-compose.yml` | postgres/pgvector, rabbitmq, minio, minio-init, api, worker, beat, prometheus |
| `docker/prometheus.yml` | scrapes `api:8000/metrics` only |
| `.env.example` | every setting in `app/config.py`, including the undecided model endpoints |
| `app/config.py` | real: typed settings, timing invariants enforced, `.env` support |
| `app/main.py` | real: app factory, all routers mounted |
| `app/api/routes_health.py` | real: `GET /healthz` returns 200 |
| `app/api/routes_*.py` | empty routers with `/v1` prefixes |
| `app/models.py` | real: `Document`, `Job`, `Chunk`, `AuditLog` ORM models mirroring D1–D6 |
| `app/schemas.py` | docstring stubs |
| `app/services/job_state.py`, `app/services/audit.py` | real: fenced state machine (`claim`, `finish`, `fail`, `schedule_retry`, `reclaim_expired`, `replay`, `expire_exhausted`, `due_retries`) + audit writer |
| `app/services/*` (remaining) | docstring stubs |
| `tests/conftest.py`, `tests/test_job_state_*.py` | real: 9 async Postgres tests covering concurrency, epoch fencing, retries, reclaim, and replay |
| `app/tasks/*` | docstring stubs |
| `app/observability/*` | docstring stubs |
| `alembic.ini`, `migrations/env.py` | real: async Alembic wiring reading `Settings.database_url` |
| `migrations/versions/0001_initial.py` | real: initial schema (`documents`, `jobs`, `chunks`, `audit_log`), partial/HNSW/GIN indexes |

## Verified

```
uv sync --frozen                     # 88 packages, exit 0
uv run pytest                        # 9 passed (tests/test_job_state_claim.py, tests/test_job_state_retry.py)
uv run ruff check .                  # all checks passed
uv run ruff format --check .         # 58 files formatted
uv run mypy app                      # 29 source files, no issues
uv run alembic current               # 0001_initial (head)
uv run alembic upgrade head          # applied cleanly on pgvector/pg17
uv run alembic downgrade base        # rolled back cleanly
uv run alembic upgrade head          # re-applied cleanly
docker compose exec -T postgres psql -U vmax -d vmax -c "\d+ chunks"  # HNSW + GIN indexes present
EXPLAIN (enable_seqscan = off)       # ix_jobs_reconcile_{dispatch,retry,lease} index scans verified
uv run python -c "from app.main import app"   # imports
GET /healthz                         # 200 {"status":"ok"}
```

## Not verified

- `docker build` and full `docker compose up` for `rabbitmq`, `minio`, `api`, `worker`, `beat`, `prometheus` (Phase 0 steps 0.3, 0.4, 0.6, 0.7; `postgres` is running on host port `5433` due to local Windows Postgres on `5432`)

## Next step

Phase 4 (Ingestion: `storage.py`, `ingestion.py`, `POST /v1/documents`), Phase 5 (Dispatch/outbox), or Phase 6 (Pipeline) — all three can proceed in parallel now that Phase 3 is complete. See [`../implementation-plan.md`](../implementation-plan.md).

## Blockers still open

Decisions `D1–D10` are now recorded in [`decisions.md`](decisions.md), unblocking Phase 2.
Remaining open items for later phases:
- `D-EMB` (Phase 6, 8) and `D-LLM` (Phase 8) endpoint/provider choices.
- Runtime/observability blockers (e.g., worker metric transport in Phase 9.2) are tracked in [`../implementation-plan.md`](../implementation-plan.md).
