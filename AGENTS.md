# AGENTS.md

Instructions for coding agents working in this repository. Read this before the
first edit, not after the first failure.

## What this is

A Python service that ingests documents asynchronously and answers questions over
them. Scaffold stage: the package imports and serves `/healthz`; no business logic
exists.

## Read in this order

1. `docs/context/project-brief.md` — what and why.
2. `docs/context/status.md` — what exists right now.
3. `docs/context/decisions.md` — what is decided and what is not.
4. `docs/implementation-plan.md` — the step you are on.
5. `docs/designs/asynchronous-document-processing.md` — the design, when the plan
   points at it.

Do not read the six review reports end to end unless a finding blocks you. The
17 open blockers are summarised in `docs/reviews/review-summary.md`.

## Hard rules

1. **Do not write schema or state-machine code before D1–D5 are recorded in
   `docs/context/decisions.md`.** The entity model, lease lifecycle, reclaim path,
   replay epoch and chunk fencing are unresolved. Code written against a guess is
   a migration you will have to un-write.
2. **`app/services/job_state.py` is the only writer of `jobs.status`.** Routes and
   tasks call it; they never issue an `UPDATE jobs SET status`.
3. **Every state-changing write carries `lease_epoch` and returns a boolean.** The
   caller branches on it. Discarding the result with `_ =` is a defect, not a
   style choice.
4. **Never key a delete or update on `document_id` alone** where a job epoch
   exists. That is the unfenced-chunk defect (blocker 5).
5. **Publish after commit, and mark `dispatched_at` only after the broker
   confirms.** A duplicate is acceptable; a lost job is not.
6. **Replay increments the epoch.** Resetting a fencing token to a lower value
   re-arms a zombie (blocker 4).
7. **No new dependency without `pyproject.toml` and `uv.lock` in the same
   change.** No exceptions for "just a small library".
8. **No secrets in code, tests, or docs.** `.env` is local and ignored.
9. **A step is done when its "Done when" line in the implementation plan passes**,
   not when the file exists. Say which line you ran.
10. **A decision made while coding is recorded in `docs/context/decisions.md` in
    the same change.** An unrecorded decision is invisible to the next agent.

## Commands

```bash
uv sync --frozen                  # install exactly what the lockfile says
uv run pytest                     # unit tests
uv run pytest -m integration      # needs the compose stack
uv run ruff check . && uv run ruff format .
uv run mypy app
docker compose up -d postgres rabbitmq minio
uv run alembic upgrade head
```

## Layout

```
app/api/          HTTP: routers, dependencies, error mapping
app/services/     domain: state machine, storage, dispatch, retrieval
app/tasks/        Celery: process_document, reconcile
app/observability logging, metrics, tracing
tests/            unit beside integration
migrations/       Alembic
docs/             srs, design, reviews, context, implementation plan
```

## Anti-patterns specific to this project

- Adding a retry timer that lives in worker memory. The design rejected that
  path; retry timing lives in `next_retry_at`.
- Adding a second locking mechanism. Single-flight is a PostgreSQL advisory lock.
- Emitting a worker metric without a transport. It will be invisible; see blocker
  13 and Phase 9 step 9.2.
- "Fixing" the design document to match the code. The design is the specification;
  if it is wrong, record the divergence and the reason in `decisions.md`.
