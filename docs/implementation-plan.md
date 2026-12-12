# Implementation Plan — Asynchronous Document Processing and Retrieval Service

**Status:** Phase 0 in progress · **Created:** 2026-12-10
**Design:** [`docs/designs/asynchronous-document-processing.md`](designs/asynchronous-document-processing.md)
**Requirements:** [`docs/srs.md`](srs.md)
**Open blockers:** [`docs/reviews/review-summary.md`](reviews/review-summary.md)

This plan sequences the build one step at a time. Every step names the files it
touches and the observable that proves it is done. A step is not done because the
file exists; it is done when its "Done when" line passes.

---

## Rule zero: Phase 1 precedes Phase 2

The design review closed with 17 open blockers, six of which decide the schema and
the state machine (entity model, lease lifecycle, reclaim path, replay epoch,
chunk fencing, retrieval contract). **Do not write `models.py`, the migration, or
`job_state.py` before Phase 1 records those decisions.** Everything in Phase 0 and
the tooling in later phases is independent of them.

If a later step contradicts the design document, the design document wins and the
step is wrong — record the conflict in `docs/context/decisions.md` rather than
drifting.

---

## Prerequisites

| Requirement | Why | Check |
|:--|:--|:--|
| `uv` ≥ 0.9 | dependency resolution, lockfile, venv | `uv --version` |
| Python 3.12 | target runtime; 3.13 is installed but 3.12 is the matrix (D0.1) | `uv python list` |
| Docker Engine + Compose v2 | Postgres/pgvector, RabbitMQ, MinIO | `docker compose version` |
| git | history; repo was uninitialised | `git --version` |
| ~10 GB free disk | images + Postgres volume + HNSW index during benchmarks | `df` |
| An embedding endpoint | 1536-dim vectors; provider undecided (D-EMB) | `curl $EMBEDDING_API_URL` |
| An LLM endpoint | answer generation; provider undecided (D-LLM) | `curl $LLM_API_URL` |
| A parser decision | MinerU vs Docling (D10) | — |

No cloud account is required. MinIO stands in for S3, and every S3 call goes
through `app/services/storage.py` so the endpoint is a setting, not a code path.

---

## Phase 0 — Scaffold and tooling

Goal: a repository that imports, builds, and starts, with zero business logic.

| # | Step | Files | Done when |
|:--|:--|:--|:--|
| 0.1 | Initialise git and ignore generated state | `.gitignore`, `.gitattributes` | `git status` lists sources only; `.venv/`, `.env`, caches ignored |
| 0.2 | Declare the project and pin the resolved graph | `pyproject.toml`, `uv.lock` | `uv sync` succeeds; `uv.lock` is committed |
| 0.3 | Container images for the two services and one scheduler | `Dockerfile`, `.dockerignore` | `docker build -t vmax-api .` succeeds |
| 0.4 | Local stack | `docker-compose.yml` | `docker compose up -d postgres rabbitmq minio` reaches healthy |
| 0.5 | Database image with pgvector | (compose) | `CREATE EXTENSION vector` succeeds |
| 0.6 | RabbitMQ with quorum queues and management UI | (compose) | `rabbitmqctl list_queues name type` shows `quorum` |
| 0.7 | Prometheus scrape config | `docker/prometheus.yml` | target `api:8000` is UP |
| 0.8 | Importable package skeleton | `app/**` | `uv run python -c "from app.main import app"` exits 0 |
| 0.9 | Runtime app with health route only | `app/main.py`, `app/api/routes_health.py` | `curl localhost:8000/healthz` → 200 |
| 0.10 | Environment template | `.env.example` | every setting in `app/config.py` has an entry |
| 0.11 | Agent and human context | `AGENTS.md`, `docs/context/*` | a reader can start work without opening 1,157 lines |

Phase 0 is deliberately code-thin. The only executable code is settings loading,
the app factory, and a health check.

---

## Phase 1 — Close the blocking decisions

Goal: six decisions written down, so Phase 2 has one correct schema.

| # | Decision | Resolves blockers | Output |
|:--|:--|:--|:--|
| 1.1 | **D1 Entity model.** One `jobs` row per job, attempts as a monotonic counter, or an `attempts` history table. Pick one, then make CUJ 1/6, the claim SQL, and `audit_log` say the same thing. | 1 | design doc §Data model rewritten; `retry_count`/`attempts` naming fixed |
| 1.2 | **D2 Lease lifecycle.** Whether `retrying` and `queued` rows carry a lease at all; if not, every transition to those states sets `lease_expires_at = NULL`. | 2 | explicit transition table |
| 1.3 | **D3 Reclaim.** Selector, transition, and publish for `processing` rows whose lease expired and whose `attempts < max_attempts`. | 3 | named reconciler pass (`reclaim_expired`) |
| 1.4 | **D4 Replay fencing.** Replay increments `lease_epoch`; state the increment and why a reset breaks fencing. | 4 | CUJ 6 and route spec agree |
| 1.5 | **D5 Chunk fencing.** Whether `chunks` carries `(job_id, lease_epoch)` or the persist runs under a `FOR UPDATE` on the job row. Pick one idempotence mechanism: upsert **or** delete-and-insert. | 5 | one mechanism, stated once |
| 1.6 | **D6 Retrieval contract.** 200 ms scoped to retrieval only, reranking measured separately; name the keyword mechanism (`ts_rank_cd` or an extension), and state the ANN parameters. | 9, 10 | Goal, NFR, and AC-06 agree |
| 1.7 | **D7 Reconciler identity.** One deployment form: beat schedules a `reconcile` task that a worker consumes, or a standalone loop. Fixes the `or` at L159. | 7 | compose and architecture match |
| 1.8 | **D8 Broker.** Keep RabbitMQ with a stated 3-node requirement, or evaluate Postgres `SKIP LOCKED` and drop the broker. The review found the current rationale unsupported. | 8 | ADR with the rejected option and why |
| 1.9 | **D9 Auth.** Separate operator credential for replay, or document the shared-token risk as accepted. | 11 | `ADMIN_TOKEN` exists or is removed |
| 1.10 | **D10 Parser.** MinerU or Docling, with the interface boundary and resource limits (ZIP inflation cap, no egress). | — | one parser, one adapter module |
| 1.11 | Re-run Stage 9 on the amended plan (protocol allows one re-audit) | — | readiness report with no open schema blocker |

Do not start Phase 2 with any of 1.1–1.5 unresolved. They change the migration,
and a migration rewritten in place is a migration you cannot trust.

---

## Phase 2 — Schema and migration

| # | Step | Files | Done when |
|:--|:--|:--|:--|
| 2.1 | ORM models mirroring D1/D5 | `app/models.py` | `metadata.create_all` on an empty DB produces the same DDL as the migration |
| 2.2 | Alembic wiring for the async engine | `alembic.ini`, `migrations/env.py` | `uv run alembic current` connects without error |
| 2.3 | Initial migration: four tables, CHECK constraints, FKs | `migrations/versions/0001_initial.py` | `alembic upgrade head` on an empty DB |
| 2.4 | Reconciler indexes: `(status, dispatched_at)`, `(status, next_retry_at)`, `(status, lease_expires_at)` partial on the relevant statuses | `0001_initial.py` | `EXPLAIN` shows index scans for all three selectors |
| 2.5 | Vector and text indexes: HNSW with named `m`/`ef_construction`, GIN on `tsv` | `0001_initial.py` | `\d+ chunks` lists both |
| 2.6 | Round-trip proof | — | `upgrade head`, `downgrade base`, `upgrade head` all succeed |

Index creation on an empty database is fast; on a populated one it needs
`CONCURRENTLY`, which Alembic cannot run inside a transaction. Record the
production path in the migration docstring now, not later.

---

## Phase 3 — State machine (the critical module)

`app/services/job_state.py` is the only module allowed to write `jobs.status`.
Every function takes the epoch and returns `False` when the guard matches no row.

| # | Step | Done when |
|:--|:--|:--|
| 3.1 | `claim(session, job_id) -> Claim \| None` — fenced, increments the counter, sets lease and `started_at` | two concurrent claims yield exactly one `Claim` |
| 3.2 | `finish(...)` and `fail(...)` — terminal writes guarded on `(id, lease_epoch)` | a stale epoch writes zero rows and reports `False` |
| 3.3 | `schedule_retry(...)` — sets `retrying`, `next_retry_at`, clears the lease per D2 | a retried row is claimable at `next_retry_at`, not at lease expiry |
| 3.4 | `reclaim_expired(...)` — per D3 | an expired `processing` row returns to `queued` and is published |
| 3.5 | `replay(...)` — per D4, increments the epoch and resets the named fields | after replay, the previous epoch fails the guard |
| 3.6 | `expire_exhausted(...)`, `due_retries(limit)` | an exhausted row fails immediately, not at lease expiry |
| 3.7 | Tests: fencing, concurrency, retry latency, replay epoch | `pytest tests/test_job_state_*.py` green |

3.3 and 3.4 are the two steps the review found missing from the plan. They are
not optional hardening; without them CUJ 3 is false and every OOM kill strands a
row.

---

## Phase 4 — Ingestion

| # | Step | Files | Done when |
|:--|:--|:--|:--|
| 4.1 | S3 adapter with typed `StorageUnavailable`, no user-supplied keys | `app/services/storage.py` | MinIO round-trip test passes; a `../` key is impossible by construction |
| 4.2 | Stream-and-hash upload, dedupe by `file_hash` | `app/services/ingestion.py` | 100 MB file hashes without exceeding a stated RSS |
| 4.3 | `POST /v1/documents` returning 202 with `job_id`, `document_id`, `status_url` | `app/api/routes_documents.py`, `app/schemas.py` | duplicate upload returns the same `document_id` |
| 4.4 | Concurrent-identical-upload test | `tests/integration/` | two parallel uploads produce one document, two 202s, no orphan S3 object |

---

## Phase 5 — Dispatch and outbox

| # | Step | Files | Done when |
|:--|:--|:--|:--|
| 5.1 | Celery config: quorum queues, acks late, prefetch 1, limits, confirms | `app/tasks/celery_app.py` | `celery -A app.tasks.celery_app inspect active_queues` shows both queues as `quorum` |
| 5.2 | `publish` with confirm timeout and unroutable return handling | `app/services/dispatch.py` | an unroutable message returns `Rejected`, not `Published` |
| 5.3 | `dispatch_pending` / `publish_due_retries` with `SKIP LOCKED` and batch limits | `app/services/dispatch.py` | publish-then-mark ordering proven by a crash-injection test |
| 5.4 | Task registration | `app/tasks/__init__.py` | `celery inspect registered` lists `process_document` and `reconcile` |

---

## Phase 6 — Pipeline

| # | Step | Files | Done when |
|:--|:--|:--|:--|
| 6.1 | Parser adapter per D10, sandboxed, with decompression and wall-clock caps | `app/services/parse.py` | a zip bomb is rejected without OOM |
| 6.2 | Chunking with a stated overlap | `app/services/chunk.py` | token counts within the stated range |
| 6.3 | Embedding call with timeout, retry classification, and no quota surprise | `app/services/embed.py` | a 429 maps to `error_class='transient'` |
| 6.4 | Fenced persist per D5 | `app/services/persist.py` | a stale epoch leaves the chunk set untouched |
| 6.5 | `process_document` orchestration, spans per stage, cleanup in `finally` | `app/tasks/process_document.py` | 5-page PDF reaches `done` with `chunk_count > 0` |
| 6.6 | Progress and stage writers (they had no writer in the design) | `app/tasks/process_document.py` | status polling shows monotonic progress |

---

## Phase 7 — Reconciler

| # | Step | Files | Done when |
|:--|:--|:--|:--|
| 7.1 | `reconcile` task with four passes: dispatch, retry-publish, reclaim, expire | `app/tasks/reconcile.py` | each pass is individually testable |
| 7.2 | Beat schedule at `RECONCILE_INTERVAL_SECONDS` | `app/tasks/celery_app.py` | beat fires the task at the configured interval |
| 7.3 | Single-flight without Redis | `app/services/dispatch.py` | two concurrent passes publish no row twice |
| 7.4 | Drill: `kill -9` a worker mid-job | — | job recovers within `lease + interval`, no manual action |
| 7.5 | Drill: hard-limit kill | — | job recovers via the reclaim pass |

Drills are the only proof that the recovery model works. Run them before Phase 8.

---

## Phase 8 — Retrieval and answer

| # | Step | Files | Done when |
|:--|:--|:--|:--|
| 8.1 | Keyword search per D6 | `app/services/retrieval.py` | ranking is the named mechanism, not "BM25" by assertion |
| 8.2 | Vector search with stated `ef_search` and filter behaviour | `app/services/retrieval.py` | a filtered query still returns the requested candidate count |
| 8.3 | RRF fusion, k=60, limit 10 | `app/services/retrieval.py` | unit-tested without a database |
| 8.4 | Rerank with timeout, order-preserving degradation | `app/services/rerank.py` | timeout returns input order and increments its counter |
| 8.5 | Generation with citation validation and untrusted-content delimiting | `app/services/generation.py` | an injected instruction in a document does not change the answer contract |
| 8.6 | `POST /v1/query` | `app/api/routes_query.py` | empty retrieval returns the fixed string without a model call |
| 8.7 | 1M-chunk benchmark with a per-stage table | `docs/benchmarks/` | numbers exist before the SLA is claimed |

8.7 is the step that converts the 200 ms goal from an assertion into a
measurement. Do not skip it because the endpoint works.

---

## Phase 9 — Observability

| # | Step | Files | Done when |
|:--|:--|:--|:--|
| 9.1 | Metric registry: names, types, labels, cardinality budget | `app/observability/metrics.py` | every metric named in the design exists once |
| 9.2 | Worker metric transport | `app/observability/metrics.py`, compose | a worker-emitted counter is visible at the scrape target |
| 9.3 | Structured logs with `correlation_id` | `app/observability/logging.py` | one upload can be traced by id across API and worker |
| 9.4 | Tracing | `app/observability/tracing.py` | one trace spans API → broker → worker stage spans |
| 9.5 | Alert rules and runbook | `docker/prometheus.yml`, `docs/runbook.md` | each alert names an action, not a dashboard |

9.2 is where the design's metrics died: worker counters in process memory never
reach `api:8000/metrics`. Multiprocess mode or a push gateway, decided here.

---

## Phase 10 — Delivery

| # | Step | Done when |
|:--|:--|:--|
| 10.1 | Retention, deletion, erasure cascade over chunks and S3 | a delete removes the document and its objects |
| 10.2 | CI: ruff, mypy, pytest, coverage gate | a red lint blocks merge |
| 10.3 | Execute the design's Verification Plan against a running stack | every step has an observable and a pass condition |
| 10.4 | Rewrite the design doc's open blockers section to match reality | no blocker is closed by assertion |

---

## Sequencing summary

```
P0 scaffold ─► P1 decisions ─► P2 schema ─► P3 state machine ─┬─► P4 ingestion
                                                              ├─► P5 dispatch
                                                              └─► P6 pipeline
                                                                       │
                              P7 reconciler ◄──────────────────────────┘
                                    │
                              P8 retrieval ─► P9 observability ─► P10 delivery
```

P4, P5 and P6 can proceed in parallel once P3 lands. P7 must precede P8: retrieval
is meaningless if a worker that dies mid-ingest leaves a document permanently
half-indexed.

---

## Current state

- Phase 0: scaffolded (Docker build/compose verification pending).
- Phase 1: `D1–D10` recorded in [`docs/context/decisions.md`](context/decisions.md).
- Phases 2–10: not started (Phase 2 is now unblocked).
- No business logic exists in the repository.
