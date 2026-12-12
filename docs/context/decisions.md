# Decisions

One row per decision. A decision is not made until it is written here, and a
decision recorded here that the design document contradicts is a bug in one of
them.

## Made during scaffolding

| ID | Decision | Reason | Reversible |
|:--|:--|:--|:--|
| D0.1 | Python 3.12, not 3.13 | 3.12 is the tested wheel matrix for asyncpg, pgvector and the OpenTelemetry instrumentation; 3.13 is installed locally and available via `uv` when the matrix catches up | cheaply |
| D0.2 | `uv` with a committed `uv.lock` | the lockfile is the pin; `pyproject.toml` carries lower bounds so security patches resolve without editing ranges | yes |
| D0.3 | Application, not a package (`[tool.uv] package = false`) | no wheel, no build step, no `src/` layout tax | yes |
| D0.4 | Compose overrides service URLs; `.env` holds host-facing values | one `.env` serves both a host-run `pytest` and the container stack without duplication | yes |
| D0.5 | One worker pool consumes `ingestion` and `reconcile` in development | runnable immediately; Phase 7 splits the reconcile queue once D7 is decided | yes |
| D0.6 | Timing invariants enforced in `Settings`, not at call sites | a bad lease/hard/soft ordering must fail at startup, not at 03:00 | no |
| D0.7 | UTF-8 without BOM, LF line endings | one encoding, no diffs that change nothing | yes |

## Made during Phase 1 (Architectural & Schema Decisions)

| ID | Decision | Reason | Reversible |
|:--|:--|:--|:--|
| D1 | **One `jobs` row per job** with monotonic `attempts` counter; replay history in `audit_log` | Eliminates the "one row per attempt" vs `attempts = attempts + 1` contradiction (blocker 1). Clients keep a stable `job_id`; `audit_log` preserves prior state on replay | with migration |
| D2 | **Clear `lease_expires_at = NULL`** on every transition to `queued` or `retrying` | Prevents a 20 s retry backoff from stalling for the 15-minute lease window (blocker 2). Only `processing` rows hold a non-null lease | yes |
| D3 | **Add `reclaim_expired` reconciler pass**: `status = 'processing'` AND `lease_expires_at < now()` AND `attempts < max_attempts` → transition to `queued` (`lease_expires_at = NULL`) + publish | Ensures a worker killed at the hard limit or by `kill -9` is recovered by the reconciler rather than stranded (blocker 3) | yes |
| D4 | **Replay increments `lease_epoch`** (never resets), resets `attempts = 0`, clears `lease_expires_at`/`next_retry_at`/`last_error`/`error_class`/`stage`, sets `status = 'queued'`, and writes `audit_log` | Resetting `lease_epoch` would allow a zombie worker from an earlier attempt to pass the epoch guard (blocker 4) | no |
| D5 | **Add `(job_id, lease_epoch)` to `chunks`**; persist uses **delete-and-insert** inside a transaction after verifying `jobs.lease_epoch` (and `status = 'processing'`) | Fences chunk writes against stale workers and picks a single idempotence mechanism that handles changing chunk counts across re-parses (blocker 5) | with migration |
| D6 | **200 ms P95 scoped to retrieval only** (hybrid search + RRF); reranking has a separate 5 s budget. Keyword ranking uses PostgreSQL native **`ts_rank_cd` + GIN** on `tsv`. Vector HNSW uses **`m=16, ef_construction=64, ef_search=40`** | Resolves the incompatible latency contracts (blocker 9) and replaces the unimplementable "BM25 on tsvector" claim with native `ts_rank_cd` (blocker 10) | yes (index rebuild for HNSW) |
| D7 | **Celery Beat schedules `reconcile` task** on a dedicated `reconcile` queue consumed by workers (single-flight via PostgreSQL advisory lock) | Fixes the "loop or beat task" contradiction (blocker 7) and aligns with `docker-compose.yml` (`beat` + `worker`) | yes |
| D8 | **Keep RabbitMQ with quorum queues** as wake-up delivery; PostgreSQL remains the authoritative execution ledger. Document 3-node quorum requirement for production (single-node in dev) | Clarifies that recovery correctness rests on PostgreSQL + lease + reconciler, not broker redelivery (blocker 8) | yes |
| D9 | **Separate `ADMIN_TOKEN`** required for `/v1/admin/*` replay endpoints | Prevents any general API caller from replaying jobs or mutating execution state (blocker 11) | yes |
| D10 | **Docling** as the document parser, executed in a sandboxed subprocess with ZIP inflation cap and no network egress | Pure-Python/local execution with clear interface boundary (`app/services/parse.py`) and resource isolation | yes |

## Open — do not block the schema, block their phase

| ID | Decision | Blocks | Status |
|:--|:--|:--|:--|
| D-EMB | Embedding provider and model, dimension 1536 | Phase 6, 8 | **open** |
| D-LLM | Answer model provider | Phase 8 | **open** |

## Superseded

None yet.
