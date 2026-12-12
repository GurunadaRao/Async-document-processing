# Architecture

Full detail: [`../designs/asynchronous-document-processing.md`](../designs/asynchronous-document-processing.md).
Diagram: [`../diagrams/hld-architecture.svg`](../diagrams/hld-architecture.svg).

## Components

| Component | Runs as | Responsibility |
|:--|:--|:--|
| API | uvicorn, stateless, N replicas | uploads, job status, query, admin replay |
| Worker | Celery, N processes | claim a job, download, parse, chunk, embed, persist |
| Reconciler | Celery Beat + `reconcile` queue task (D7) | dispatch undispatched rows, publish due retries, reclaim expired leases, expire exhausted jobs |

## Stores

| Store | Holds | Owns correctness for |
|:--|:--|:--|
| PostgreSQL | documents, jobs, chunks, vectors, audit log | every state transition and every fenced write |
| RabbitMQ | work messages (quorum queues; 3-node in prod, D8) | wake-up delivery, not state |
| S3-compatible | original files, result artifacts | bulk bytes |

The split matters: a job's state is a row, not a message. Losing a message must
be recoverable by republishing from the row. Losing the broker must not lose work.

## Data flow

```
POST /v1/documents
  → stream to S3, hash, insert document + job (one transaction)
  → publish job id (publisher confirm)  → mark dispatched
  → 202 {job_id}

worker
  → claim: status=queued, attempts<max, lease free → set lease_epoch, lease_expires_at
  → download → parse → chunk → embed → upload results
  → finish: epoch-guarded write → done

reconciler (every RECONCILE_INTERVAL_SECONDS)
  → dispatch rows with no dispatch time
  → publish rows whose next_retry_at has passed
  → reclaim processing rows whose lease expired
  → fail rows whose attempts are exhausted
```

## Timing budget

| Bound | Value | Meaning |
|:--|:--|:--|
| Soft limit | 540 s | `SoftTimeLimitExceeded` → classified retry |
| Hard limit | 600 s | process killed; row must be reclaimed, not waited on |
| Lease | 900 s | claim validity; must exceed the hard limit |

Invariant: `soft < hard < lease`. `app/config.py` refuses to start otherwise.
The lease is the recovery bound. The broker is not.

Other constants: publish confirm timeout 250 ms, dispatch staleness 120 s,
reconcile interval 2 s, max attempts 3, reranker timeout 5 s.

## Known-weak points

Carried here so nobody rediscovers them as a surprise:

- Worker metrics never reach the scrape target as designed (blocker 13; addressed in Phase 9.2).
- `D1–D10` are resolved in [`decisions.md`](decisions.md); `D-EMB` and `D-LLM` remain open until Phases 6 and 8.
