# V-MAX

Asynchronous document processing and retrieval service: upload a PDF or DOCX, poll
a job, then ask questions over the indexed chunks with citations.

**Status: scaffold.** The package imports and serves `/healthz`. There is no
business logic, no database schema, and no queue wiring yet. Sixteen of the
design's mechanisms are still open decisions — see
[`docs/reviews/review-summary.md`](docs/reviews/review-summary.md).

## Quick start

```bash
cp .env.example .env          # fill in the model endpoints when you get to Phase 6
uv sync --frozen
docker compose up -d postgres rabbitmq minio
uv run uvicorn app.main:app --reload
curl localhost:8000/healthz   # {"status":"ok"}
```

RabbitMQ management UI: <http://localhost:15672> (`vmax` / `vmax`).
MinIO console: <http://localhost:9001> (`minioadmin` / `minioadmin`).
Prometheus: <http://localhost:9090>.

## Documentation

| Document | Purpose |
|:--|:--|
| [`docs/srs.md`](docs/srs.md) | requirements baseline, numbered |
| [`docs/designs/asynchronous-document-processing.md`](docs/designs/asynchronous-document-processing.md) | the design |
| [`docs/reviews/review-summary.md`](docs/reviews/review-summary.md) | the review record and 17 open blockers |
| [`docs/implementation-plan.md`](docs/implementation-plan.md) | phased build order, one step at a time |
| [`docs/context/`](docs/context/) | short context files for a new person or agent |
| [`AGENTS.md`](AGENTS.md) | rules for coding agents |

## Layout

```
app/
  api/            routers and dependencies        (stubs)
  services/       state machine, storage, dispatch, retrieval   (stubs)
  tasks/          Celery worker and reconciler    (stubs)
  observability/  logs, metrics, traces           (stubs)
  config.py       typed settings, timing invariants
  main.py         app factory
docker/           prometheus config
migrations/       Alembic (empty until Phase 2)
tests/            unit and integration
docs/             requirements, design, reviews, context, plan
```

## Why the scaffold is thin

The design review closed with five unresolved decisions that change the schema
(entity model, lease lifecycle, reclaim path, replay epoch, chunk fencing).
Writing models or migrations before those are recorded would produce code that has
to be deleted. The scaffold therefore stops at tooling, configuration, and a health
route, and `docs/implementation-plan.md` starts the real work at Phase 1.

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format .
uv run mypy app
```

Conventions and the definition of done: [`docs/context/conventions.md`](docs/context/conventions.md).
