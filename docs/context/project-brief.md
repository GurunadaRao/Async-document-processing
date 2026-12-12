# Project Brief

## What it is

A backend service that turns document ingestion from a blocking script into a
durable workload. A client uploads a PDF or DOCX, gets `202` with a job id, and
polls status. When processing finishes, the document's chunks are searchable, and
a second endpoint answers questions over them with citations.

Two capabilities, one service:

1. **Ingestion.** Upload → parse → chunk → embed → store, retried and recoverable
   across process death.
2. **Retrieval.** Hybrid keyword plus vector search, fused, reranked, answered by
   a model with `chunk_id` citations.

## What it is not

- Not multi-tenant. A `tenant_id` filter is a prerequisite before `/v1/query`
  leaves a trusted network.
- Not a document management system. No versioning of a document's content; the
  file hash is the identity.
- Not a general queue platform. The broker carries work messages only.

## Stack

Python 3.12 · FastAPI · Celery over RabbitMQ · PostgreSQL 17 with pgvector ·
S3-compatible object storage · Prometheus and OpenTelemetry.

## Where the truth lives

| Question | File |
|:--|:--|
| What is required, numbered | [`../srs.md`](../srs.md) |
| How it is designed, in full | [`../designs/asynchronous-document-processing.md`](../designs/asynchronous-document-processing.md) |
| What the review found wrong with it | [`../reviews/review-summary.md`](../reviews/review-summary.md) |
| What to build, in what order | [`../implementation-plan.md`](../implementation-plan.md) |

The review found 17 open blockers. The design is detailed and internally argued,
but it is not approved for implementation as written. Read
`../reviews/review-summary.md` before assuming any mechanism in the design works.
