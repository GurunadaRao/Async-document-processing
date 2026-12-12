# Asynchronous Document Processing and Retrieval Service

*   **Author:** V-MAX engineering
*   **Status:** Draft
*   **Date:** 2026-12-10

--------------------------------------------------------------------------------

## Overview

This service turns document ingestion from a blocking script into a durable
backend workload. A client uploads a PDF or DOCX, receives an accepted response
immediately, and polls a job until parsing, chunking, and embedding finish. A
separate query endpoint answers questions by combining keyword and vector search
over the resulting chunks and citing the passages it used.

PostgreSQL is the authority for what happened to each upload. RabbitMQ carries
work messages only, in quorum queues that survive a broker restart and redeliver
when a consumer's connection drops rather than on a global timer. If the broker
loses a message, a database reconciler recreates it. That split is the difference
between a queue that usually works and a system whose state survives a crash.

## The Problem

Document processing currently runs inside the request that uploads the file. A
50-page PDF takes minutes to parse: the request blocks, a client timeout cancels
work that was already paid for, and a process restart leaves no record of what
was half-done. There is no way to answer "where is my document" or "why did it
fail" without reading logs.

The SRS this design succeeds specifies the outward behaviour: 202 responses, a
job identifier, lease-based recovery, hybrid retrieval. It does not specify the
data model that makes those behaviours possible. It returns a `job_id` and
exposes `GET /v1/jobs/{job_id}`, while defining only a `documents` table. A file
and an attempt are different objects: one file can be retried three times and
replayed once, and each attempt has its own status, error, lease, and timing.
Storing attempts on the file row erases that history on replay and makes "how
many attempts did this file take" unanswerable.

Three consequences follow, and they set the scope of this design:

1.  Without a separate job row, replay destroys the audit trail and double-counts
    metrics.
2.  Without a fencing token, a worker whose lease expired can still write a
    terminal status after a new worker has taken over.
3.  Relying on the broker's retry timer to move `retrying` back to `queued` loses
    the retry when that worker dies during backoff, because the scheduled
    message lives in the worker's memory.

## Goals

*   Accept an upload and return 202 with a job identifier in 500 ms P99 or less,
    excluding the object-store transfer.
*   Never lose an accepted upload: every row in `queued` or `retrying` is either
    claimed or re-queued by a reconciler within one lease period plus one
    reconciler interval.
*   Guarantee at-most-one effective execution per attempt: a stale worker cannot
    overwrite a newer attempt's result.
*   Produce no duplicate chunks or embeddings when a job is re-run.
*   Complete a 50-page PDF end to end in 120 s P95 or less.
*   Answer a hybrid query in 200 ms P95 or less over one million chunks, with
    reranking either inside that budget or explicitly excluded from it.
*   Keep every state transition in one service class, so claim, retry, failure,
    and replay share one code path.

## Non-Goals

*   Frontend UI, chat client, or document viewer.
*   Model training, fine-tuning, or building a parser. MinerU or Docling remain
    black boxes behind an interface.
*   Multi-region deployment or active-active failover in this version.
*   Per-tenant authorization and document scoping in this version. This is an
    accepted risk that must be closed before the query endpoint is exposed
    outside a trusted network; the design records it as a blocking prerequisite,
    not as a feature.
*   Streaming token-by-token answers. The query endpoint returns a complete
    answer.
*   Document versioning. Re-uploading changed content creates a new document.

## Critical User Journeys (CUJs)

### CUJ 1: Upload a document and watch it finish

*   **Given**: a client with a valid token; PostgreSQL, RabbitMQ and the object
    store reachable; a 20-page PDF under 100 MB.
*   **When**: the client sends `POST /v1/documents` as multipart form data.
*   **Then**: the response is 202 within 500 ms P99, carrying `job_id`,
    `document_id` and `status_url`. The document and job rows are committed in one
    transaction. Polling `GET /v1/jobs/{job_id}` moves `queued` → `processing`
    with a `stage` → `done` with `chunk_count`, and `chunks` holds a dense
    `chunk_index` sequence for that document.

### CUJ 2: A worker dies mid-parse

*   **Given**: a job in `processing` with a live 15-minute lease, and a worker
    that is killed after its last database write.
*   **When**: the worker's connection drops. The broker requeues the message
    immediately; the duplicate is consumed, the claim matches no row because the
    lease is still live, and it is acknowledged without work. The lease then
    expires and the reconciler republishes.
*   **Then**: a second worker claims with `lease_epoch` incremented and completes
    the job. `attempts` equals the number of claims, there is exactly one chunk
    set, and `duplicate_delivery_total` or `stale_write_rejected_total` shows the
    discarded work.

### CUJ 3: Storage goes down and comes back

*   **Given**: a job in `processing` while the object store returns 503.
*   **When**: the worker classifies the failure as transient, sets `retrying` and
    `next_retry_at`, and acknowledges the message.
*   **Then**: the row is visible in SQL as `retrying` with a due time, the
    reconciler republishes after the backoff, and the job reaches `done` with no
    operator action. `retry_scheduled_total` increments once per scheduled retry.

### CUJ 4: The same bytes are uploaded twice

*   **Given**: a document with a given SHA-256 already exists and is `done`.
*   **When**: a client uploads identical bytes, possibly concurrently from two
    connections.
*   **Then**: both requests receive the same `document_id` and `job_id`, exactly
    one document row exists, and no second job is created. A duplicate of a
    `failed` job returns the failed job rather than silently starting new work.

### CUJ 5: Ask a question over the corpus

*   **Given**: at least one document with embedded chunks.
*   **When**: a client sends `POST /v1/query` with a question and optionally a
    `document_ids` filter.
*   **Then**: BM25 and vector search each return top 50, RRF with k=60 fuses them,
    top 10 go to the reranker under a 5-second budget, and top 3 reach the model.
    Every returned `chunk_id` exists in the retrieved set. Empty retrieval returns
    the fixed string without calling the model.

### CUJ 6: An operator replays a failed job

*   **Given**: a job in `failed` status and an operator holding a token.
*   **When**: the operator sends `POST /v1/admin/jobs/{job_id}/replay` with a
    reason.
*   **Then**: the response is 202; the job is `queued`, `attempts` is reset,
    `lease_epoch` is incremented, `next_retry_at` is cleared, and `audit_log`
    holds the prior status, attempts and `last_error`. A job that is not `failed`
    returns 409.

## Technical Plan (Architecture)

### Components

Four runnable processes share three data stores.

*   **API** (FastAPI, stateless): accepts uploads, serves job status, runs the
    query endpoint, exposes the admin replay action.
*   **Worker** (Celery): claims a job, downloads the file, parses, chunks,
    embeds, writes results.
*   **Reconciler** (a single leader-elected loop, or a Celery beat task):
    republishes undispatched jobs, expires stale leases, fails exhausted jobs.
*   **Stores**: PostgreSQL (documents, jobs, chunks, vectors), RabbitMQ with
    quorum queues (work messages only), S3-compatible storage (original files and
    results).

```text
 client
   │  1. POST /v1/documents
   ▼
 ┌────────┐   2. insert document + job (one transaction)
 │  API   │──────────────────────────────►┌────────────┐
 └────────┘                               │ PostgreSQL │
   │  3. 202 {job_id}                     │ documents  │
   │                                      │ jobs       │
   │  4. poll GET /v1/jobs/{id}           │ chunks     │
   ▼                                      └────────────┘
 client                                        ▲   ▲
                                               │   │ 5. claim (epoch++),
                                               │   │    guarded writes
                                     ┌─────────┘   │
                                     │             │
                               ┌───────────┐   ┌───┴──────┐
                               │Reconciler │──►│ RabbitMQ │
                               │(outbox +  │   │ quorum   │
                               │ lease GC) │   │ queues   │
                               └───────────┘   └───┬──────┘
                                                   │ 6. consume, ack late
                                                   ▼
                                             ┌──────────┐
                                             │  Worker  │──► S3 (download, upload)
                                             └──────────┘──► embedding provider
```

### Data model

A file and an attempt are separate rows. One document is uploaded once; one job
is one attempt to process it. Retries and replay create new attempts, not new
documents.

**`documents`** holds immutable content identity:

| Column | Notes |
|:---|:---|
| `id` UUID | primary key, also the S3 prefix |
| `file_hash` TEXT | SHA-256, **UNIQUE** |
| `original_filename` TEXT | stored for display, never used in an S3 key |
| `content_type` TEXT | validated PDF or DOCX |
| `size_bytes` BIGINT | enforced at 100 MB |
| `s3_key` TEXT | `uploads/{document_id}/original` |
| `created_at` TIMESTAMPTZ | |

**`jobs`** holds execution state, one row per attempt:

| Column | Notes |
|:---|:---|
| `id` UUID | this is the `job_id` returned to clients |
| `document_id` UUID | FK, indexed |
| `status` TEXT | five states, CHECK constraint |
| `stage` TEXT | `parse`, `chunk`, `embed`, `persist`, `done` |
| `attempts` INT | incremented on claim |
| `max_attempts` INT | default 3 |
| `lease_epoch` INT | fencing token, incremented on claim |
| `lease_expires_at` TIMESTAMPTZ | |
| `next_retry_at` TIMESTAMPTZ | set when status becomes `retrying` |
| `dispatched_at` TIMESTAMPTZ | last successful broker publish |
| `correlation_id` UUID | |
| `last_error` TEXT | |
| `error_class` TEXT | `transient`, `permanent`, `exhausted` |
| `progress` SMALLINT | 0–100, coarse |
| `chunk_count` INT | set on success |
| `created_at`, `started_at`, `finished_at` | |

**`chunks`** holds retrievable units:

| Column | Notes |
|:---|:---|
| `id` UUID | primary key |
| `document_id` UUID | FK |
| `chunk_index` INT | **UNIQUE (document_id, chunk_index)** |
| `content` TEXT | |
| `token_count` INT | |
| `embedding` VECTOR(1536) | HNSW index |
| `embed_model` TEXT | model identity, so re-embedding is traceable |
| `tsv` TSVECTOR | generated, GIN index for BM25 |

The unique chunk key is what makes re-running a job idempotent: a second attempt
upserts the same rows instead of appending duplicates.

**`audit_log`** holds administrative actions, which must survive the row they
describe being reset:

| Column | Notes |
|:---|:---|
| `id` BIGSERIAL | primary key |
| `action` TEXT | `replay` in this version |
| `job_id` UUID | indexed, not a foreign key: the record outlives the job row |
| `operator` TEXT | token label or caller identity |
| `reason` TEXT | free-text from the admin request |
| `prior_state` JSONB | status, attempts, `last_error` at the moment of action |
| `created_at` TIMESTAMPTZ | |

Replay resets `attempts` on the job so the retry budget is usable again. The prior
values live here, which is why the reset no longer destroys the history the SRS
asks for.

### Claim and fencing

The claim is one statement. It returns the epoch the worker must present for
every later write.

```sql
UPDATE jobs
SET status = 'processing',
    attempts = attempts + 1,
    lease_epoch = lease_epoch + 1,
    lease_expires_at = now() + interval '15 minutes',
    started_at = coalesce(started_at, now()),
    next_retry_at = NULL
WHERE id = $1
  AND attempts < max_attempts
  AND (
        (status IN ('queued', 'retrying')
         AND (lease_expires_at IS NULL OR lease_expires_at < now()))
     OR (status = 'processing' AND lease_expires_at < now())
      )
RETURNING lease_epoch, attempts;
```

Two deliberate changes from the SRS version:

*   A `queued` row with a live lease cannot be claimed. The SRS predicate
    (`lease_expires_at IS NULL OR lease_expires_at < now()`) let that happen.
*   `attempts < max_attempts` is part of the claim, so an exhausted job is never
    handed to a worker.

Every terminal write carries the epoch. A worker whose lease expired fails this
guard silently, which is the correct outcome:

```sql
UPDATE jobs SET status = 'done', finished_at = now(), chunk_count = $3
WHERE id = $1 AND lease_epoch = $2 AND status = 'processing';
```

The reconciler fails rows that remain unclaimed past their budget:

```sql
UPDATE jobs SET status = 'failed', error_class = 'exhausted',
                last_error = 'attempts exhausted', finished_at = now()
WHERE status IN ('queued', 'retrying', 'processing')
  AND attempts >= max_attempts
  AND (lease_expires_at IS NULL OR lease_expires_at < now());
```

### Dispatch: the jobs table is the outbox

The API inserts the document and the job in one transaction and returns 202. It
does not publish to RabbitMQ inside that transaction.

Publishing has two paths, and only one of them is a correctness mechanism:

1.  **Fast path**: after commit, the API publishes the job id with publisher
    confirms enabled and waits up to 250 ms for the broker's confirm. A confirm
    means a quorum queue has accepted and replicated the message, which is a
    stronger signal than a Redis publish. It is still only a fast path: a timeout
    or a refused channel does not fail the upload.
2.  **Guarantee**: the reconciler selects `queued`/`retrying` rows whose
    `dispatched_at` is null or older than two minutes, publishes them, then
    updates `dispatched_at`.

Publish happens before the marker update. A crash in between produces a
duplicate message, which the claim rejects. The reverse order would produce the
one state the SRS forbids: a row with no message.

Messages are published with the `mandatory` flag and a return handler. RabbitMQ
silently drops a message routed to a missing queue if `mandatory` is off, which
would look like a successful publish and leave `dispatched_at` set on a job with
no message. A returned message is treated as not published: the marker update is
skipped and the reconciler retries on the next pass.

This replaces `transaction.on_commit` as a guarantee. `on_commit` remains only as
the fast path, where losing it costs latency, not correctness.

**Duplicate deliveries are normal.** With `acks_late` and
`task_reject_on_worker_lost`, a killed worker's unacknowledged message is requeued
as soon as its connection drops, which can be minutes before the fifteen-minute
lease expires. The second worker consumes it, the claim returns no row because
the lease is still live, and the worker acknowledges and exits without work. The
reconciler republishes after the lease expires or `next_retry_at` passes. This is
the expected path, not an error, and it increments `duplicate_delivery_total`
so the rate is visible.

### Worker pipeline

The worker holds the epoch for the whole run and uses a per-attempt directory:

```text
/tmp/egm/{job_id}/{lease_epoch}/
```

Nothing is shared between attempts, so two workers on one host cannot collide.

1.  Claim, then create the attempt directory.
2.  Download `uploads/{document_id}/original` to the directory.
3.  Parse to Markdown and metadata.
4.  Chunk to 512–1024 tokens with overlap; assign dense `chunk_index` values.
5.  Embed in batches; record the model identity.
6.  Upload Markdown and chunk JSON to `results/{document_id}/`.
7.  In one transaction: delete chunks for the document, insert the new set with
    `ON CONFLICT (document_id, chunk_index) DO UPDATE`, then mark the job `done`
    with the epoch guard.
8.  Remove the attempt directory.

Artifacts are uploaded before the database commit. A crash between them leaves
orphan objects that the next attempt overwrites, which is cheaper than a `done`
row pointing at missing files.

### Error handling

The SRS's `self.retry(countdown=2^attempts)` is not the recovery mechanism, and
changing brokers does not make it one. A Celery countdown is held in the worker
process, not in RabbitMQ: the message is delivered immediately and parked in
memory until its ETA. A worker crash during backoff loses the retry while the row
stays `retrying` forever. Moving the timer into the broker would need a TTL queue
plus a dead-letter exchange, which Alternative D rejects. The worker therefore
records the retry in PostgreSQL and acknowledges the message:

| Condition | Classification | Action |
|:---|:---|:---|
| S3 5xx, network reset, parser timeout | transient | `retrying`, `next_retry_at = now() + 2^attempts × 10s`, ack |
| Encrypted PDF, corrupt container, unsupported subtype | permanent | `failed`, `error_class = 'permanent'`, ack |
| `SoftTimeLimitExceeded` | transient | retry once on the heavy queue; second occurrence `failed` |
| `MemoryError`, OOM kill | transient | retry with a higher-memory queue route, then `failed` |
| `attempts >= max_attempts` | exhausted | `failed`, `error_class = 'exhausted'` |

The reconciler republishes `retrying` rows once `next_retry_at` passes. Celery
countdowns are not used anywhere in this design: they are the mechanism that
produced the stuck-`retrying` state.

### Timing budget

One ordering matters more than the absolute values:

```text
soft time limit   9 min   → SoftTimeLimitExceeded raised
hard time limit  10 min   → worker killed, channel closes, message requeued
lease            15 min   → another worker may claim
```

The lease must outlive the hard limit, and RabbitMQ has no `visibility_timeout`:
redelivery happens when the consumer's channel or connection drops, so the
requeued message can arrive while the old lease is still valid. The claim
predicate is what stops the second worker from starting early; the duplicate is
acked and discarded, and the reconciler republishes after lease expiry. The SRS
set both the lease and the hard limit to ten minutes, which makes a long parse
and a recovery race each other by design.

Lease renewal is not implemented in this version. A job that legitimately needs
more than fifteen minutes fails and retries, which is acceptable at the 50-page
target size and is recorded as an open question.

### Retrieval path

```text
query ──► embed query ──┬─► BM25 top 50 (GIN, tsv)
                        └─► vector top 50 (HNSW, cosine)
                                  │
                             RRF, k=60
                                  ▼
                            fused top 10
                                  ▼
                    cross-encoder rerank (5 s budget)
                                  ▼
                            final top 3 ──► LLM ──► answer + sources
```

*   Both branches run in one SQL statement or two concurrent queries; fusion is
    arithmetic over ranks and does not need a second service.
*   The reranker has a five-second budget. On timeout the fused order is used and
    a counter increments, so degradation is visible instead of silent.
*   Every returned source is validated against the retrieved set. The model
    cannot introduce a `chunk_id` that retrieval did not produce.
*   The query accepts an optional `document_ids` filter that becomes a `WHERE`
    clause on both branches. Without the filter the search covers the corpus,
    which is acceptable only on a trusted network — see Non-Goals.

### Observability

*   `correlation_id` is generated by the API, stored on the job, copied into
    Celery headers, and bound into every log record by a context variable.
*   Spans follow the pipeline: `document.process` with `s3.download`,
    `parse.execute`, `chunk.split`, `embed.batch`, `s3.upload_result`, and
    `status.update` as children.
*   Metrics: `documents_processed_total{status}` incremented only on terminal
    transitions, `parse_duration_seconds`, `chunk_count`, `embed_duration_seconds`,
    `queue_depth`, `retry_scheduled_total`, `stale_write_rejected_total`,
    `duplicate_delivery_total`, `rerank_timeout_total`, and
    `reconcile_lag_seconds`.
*   The dead-letter queue is a state, not a queue. A failed job is a row with
    `status = 'failed'`; the DLQ size is `count(*) WHERE status = 'failed'` and
    replay is an update on that row. Nothing has to move between systems.

### Decisions taken in this section

*   **Jobs table as the outbox** instead of a separate outbox table: the row that
    must not be lost already exists, so a second table would duplicate it.
*   **Epoch fencing** instead of comparing timestamps on write: clocks and
    ordering make timestamp comparison fragile, and an integer is exact.
*   **Embedding inline** in the ingestion task for this version. Splitting it to
    the `embedding` queue adds a second claim protocol and a partial-result state.
    The trigger to split is embedding time exceeding one third of total job time.
*   **Failed jobs double as the DLQ**, so `dlq_size` is a query rather than a
    second queue that can drift from the state table.
*   **RabbitMQ with quorum queues** instead of Redis: redelivery is per message
    when a consumer's connection drops, so recovery does not wait out a global
    `visibility_timeout` sized for the lease. Redis leaves the stack entirely —
    the reconciler's single-flight lock becomes a PostgreSQL advisory lock, so the
    change is one stateful service for another, not a net addition.
*   **Retry timing stays in PostgreSQL** even with a broker that could own it.
    The broker would hold the timer, but `next_retry_at` keeps "which jobs are
    backing off and until when" answerable in one query and testable without a
    broker.

### Open questions

*   **Lease renewal**: a heartbeat-based renewal would allow long documents
    without a fifteen-minute ceiling. It also adds a write every interval per
    running job. Not needed at the target size, needed for 500-page files.
*   **Embedding model migration**: `embed_model` makes the current model visible,
    but re-embedding a million chunks while serving queries needs a dual-read or
    shadow-index plan that this design does not specify.
*   **Reranker placement in the latency budget**: the 200 ms P95 cannot include a
    cross-encoder on ten pairs on CPU. Either reranking is excluded from the
    retrieval budget or it moves to a warm GPU service. The target in the SRS is
    ambiguous on this point.

## Alternatives Considered

### Alternative A: Process the document inside the upload request

*   **Pros**: no broker, no worker, no state machine. The client knows the
    outcome immediately and there is nothing to reconcile.
*   **Cons**: a 50-page parse holds an HTTP connection for minutes. A client
    timeout abandons work that was already paid for. A deploy or crash loses
    in-flight work with no record. Concurrency is bounded by web workers, so one
    large PDF starves status queries.
*   **Reason for Rejection**: it fails the first two goals directly — no fast
    acknowledgement, and no way to recover an interrupted upload.

### Alternative B: One `documents` table with attempt fields on it

This is the SRS schema: `status`, `attempts`, `lease_expires_at`, and
`last_error` all live on the document row.

*   **Pros**: one row per file, no join to answer "what is happening", and the
    simplest possible status query.
*   **Cons**: replay must reset `attempts` and overwrite `last_error`, which
    deletes the history replay is supposed to audit. A second attempt has no row
    of its own, so `GET /v1/jobs/{job_id}` has nothing stable to read. Two
    concurrent attempts overwrite each other's status. Terminal-transition
    counters double-count replayed work.
*   **Reason for Rejection**: replay, audit, and retry cannot all be correct on
    one row. Splitting the table is one join and removes all four problems.

### Alternative C: Redis as the broker

*   **Pros**: fewer concepts if Redis is already operated for caching, and the
    Celery default transport is well trodden. Lower per-message overhead than a
    replicated quorum queue.
*   **Cons**: redelivery depends on a single global `visibility_timeout`, so a
    dead worker's message stays invisible for a window sized for the lease, and
    the same number applies to every queue. Durability depends on AOF and replica
    settings rather than per-message replication. Delayed retry needs a plugin or
    a hand-rolled sorted set, and there is no per-message redelivery count.
*   **Reason for Rejection**: recovery latency would be tied to a timeout rather
    than to the moment a worker's connection drops, and the design relies on fast
    redelivery to shorten incident recovery. This flips if Redis is already
    operated, the team will not run a second broker, and a recovery delay equal
    to the visibility window is acceptable.

### Alternative D: Let the broker own the retry delay

Set status to `retrying` and let RabbitMQ hold the timer through a TTL queue that
dead-letters into the work queue.

*   **Pros**: no `next_retry_at` column, no republish path, and the timer lives in
    the broker instead of a worker process, so backoff survives a worker restart.
*   **Cons**: retry timing moves out of SQL, so "which jobs are backing off and
    until when" becomes a broker query. Per-message delays need one TTL queue per
    delay bucket, and RabbitMQ expires only from the head of a queue, so mixed
    TTLs in one queue delay messages longer than intended. Testing republish
    timing becomes a broker-timing test, and the reconciler still exists for
    dispatch, so the component count does not fall.
*   **Reason for Rejection**: it trades a queryable state column and a single
    recovery path for broker topology it does not remove. A plain Celery
    `countdown` is not a candidate at all: the ETA lives in the worker's memory,
    so a crash during backoff loses the retry deterministically.

### Alternative E: Compare lease timestamps on every write

Guard terminal writes with `WHERE lease_expires_at = :expected` instead of
adding an epoch column.

*   **Pros**: no schema change, no counter to reason about, and the guard reads
    as the obvious expression of "my lease is still valid".
*   **Cons**: correctness depends on timestamps matching exactly across a
    round trip, and on clock behaviour between the application and the database.
    A statement that compares against `now()` may evaluate at a different instant
    than the read that produced the expected value.
*   **Reason for Rejection**: an integer compare is exact, costs one column, and
    does not depend on clocks agreeing.

### Alternative F: A dedicated vector database (Qdrant, Milvus)

*   **Pros**: better ANN performance and filtering at large scale, independent
    scaling from the state database, and purpose-built index tuning.
*   **Cons**: a second source of truth. Chunk text, vectors, and job state must
    be kept consistent across two systems with their own failure modes, backups,
    and restore ordering.
*   **Reason for Rejection**: at one million chunks, pgvector with HNSW is
    adequate and keeps text, vectors, and the job that produced them in one
    transaction. The trigger to revisit is index size exceeding available RAM or
    query QPS exceeding what one Postgres primary can serve.

## Non-Functional Requirements

Only the items that carry risk for this design are listed. The SRS target table is
the source for numbers; this section states where the numbers conflict with the
architecture or with each other.

### Security and privacy

*   **Tenant scoping is absent.** Any caller with the token can query the whole
    corpus and read source snippets from every document. This is a blocking
    prerequisite, not a backlog item, before the endpoint leaves a trusted
    network. It is recorded in Non-Goals for the same reason.
*   **`/metrics` is unauthenticated** by deliberate exception to NFR-SEC-01.
    Prometheus cannot present a bearer token. If the metric endpoint is reachable
    from outside the cluster, it must be restricted at the network layer.
*   **TLS is not terminated in the application.** NFR-SEC-02 is satisfied at the
    proxy or load balancer; nothing in this codebase enforces it, so the
    deployment must.
*   **Logs exclude document content.** Only filename, hash, ids and stage are
    logged, and the `Authorization` header is redacted at the logging layer.

### Performance

*   **The retrieval target and the reranker conflict.** 200 ms P95 cannot contain
    a cross-encoder pass on ten pairs on CPU. Either reranking sits outside that
    budget or it runs on a warm service. The SRS does not say which, and this
    design does not resolve it; it records the ambiguity.
*   **The 120 s P95 end-to-end target is unvalidated.** It depends on the chosen
    parser's throughput for a 50-page PDF, which has not been measured. The
    fifteen-minute lease is an indirect cap on document size.
*   **Status queries have their own target** (50 ms P99) which the single-row
    join satisfies at any realistic volume; it is not a sizing driver.

### Reliability and rollout

*   **One Postgres primary holds state and vectors.** Losing it stops ingestion
    and retrieval together, and the HNSW index competes for the same memory as
    the working set. This is the accepted cost of one transactional store.
*   **The migration is forward-only in practice.** It creates three tables plus
    the `vector` extension and an `audit_log`; rolling the image back leaves the
    schema in place, which is safe, but replaying queued messages after a broker
    swap is not. The Redis to RabbitMQ change has no message-level rollback.
*   **Recovery depends on one reconciler loop.** If beat stops, leases still
    expire but nothing republishes. `reconcile_lag_seconds` is the metric that
    makes that visible; an alert on it is required, not optional.

### Cost and operations

*   **RabbitMQ is a new stateful service** with quorum queues on disk, replacing
    Redis. Memory and disk per queue must be sized for peak ingestion backlog.
*   **The reconciler and beat are two more processes** to deploy, monitor and
    restart, though they can share the application image.

--------------------------------------------------------------------------------

### Additional Resources

*   `docs/srs.md` — the requirements document this design succeeds.
*   PostgreSQL `pgvector` HNSW index documentation, for the index parameters the
    migration does not tune.
*   Celery documentation on late acknowledgement, worker-lost rejection and AMQP
    publisher confirms.
*   RabbitMQ quorum queue documentation, for the durability and flow-control
    settings behind the durability claim.
*   MinerU and Docling documentation, as the parser candidates behind the
    `parse.execute` stage.
*   OpenTelemetry semantic conventions for the span attributes named in FR-OBS-02.

### Future Improvements

*   **Lease heartbeat.** Renewal would remove the fifteen-minute ceiling and let
    the system accept 500-page documents without a retry cycle.
*   **Embedding model migration.** `embed_model` records what produced a vector,
    but dual-read or a shadow index is needed to re-embed a live corpus.
*   **Separate embedding queue.** The trigger is embedding time exceeding one
    third of total job time; the cost is a second claim protocol.
*   **Tenant identity end to end.** A tenant column on documents and chunks plus
    a mandatory filter on both retrieval branches.
*   **Outbox with change-data-capture.** The jobs table already serves as the
    outbox; CDC would remove the reconciler's polling in favour of a log tail.
*   **Document versioning.** Re-uploading changed content currently creates a new
    document; a version chain would let old and new chunks coexist deliberately.

## Divergences from the SRS

Settled during drafting. Each line names what the SRS says and what this design
does instead, so a later reader does not rediscover the difference as a defect.

| # | SRS position | This design |
|:--|:--|:--|
| 1 | Celery + Redis; compose runs `redis:7` | RabbitMQ quorum queues; Redis removed entirely |
| 2 | One `documents` table; claim on `documents` by `document_id` | `documents` + `jobs`; claim on `jobs` by `job_id` |
| 3 | Transient errors use `self.retry(countdown=2^attempts)` | No Celery countdown; `retrying` + `next_retry_at`, republished by the reconciler |
| 4 | Backoff is `2^attempts` seconds | `2^attempts × 10 s` |
| 5 | Lease 10 minutes, `task_time_limit` 600 s (equal) | Lease 900 s, hard limit 600 s, soft limit 540 s |
| 6 | `visibility_timeout = 3600` | Removed; the AMQP transport ignores it |
| 7 | `MemoryError` is permanent, never retried | Transient; retried on a larger-memory route, then failed |
| 8 | At least `ingestion` and `embedding` queues | Embedding inline in the ingestion task; split trigger recorded |
| 9 | `file_hash` is a non-unique index | `file_hash` is UNIQUE |
| 10 | Object key `uploads/{document_id}/{original_filename}` | `uploads/{document_id}/original` |
| 11 | 202 returned "on successful dispatch" | 202 returned after commit; dispatch guaranteed by the reconciler |
| 12 | `dlq` queue, not consumed, manual inspection | DLQ is `status = 'failed'`; `dlq_size` is a query |
| 13 | All endpoints require Bearer (NFR-SEC-01) | `/metrics` is unauthenticated by exception |
| 14 | `celery_tasks_total` required by FR-OBS-03 | Not implemented; job-level counters replace it |
| 15 | Query has no document or tenant scope | Optional `document_ids`; tenant scoping is a blocking prerequisite |
| 16 | Response carries `progress`; schema has no such column | `progress` and `chunk_count` added to `jobs` |

Two additions with no counterpart in the SRS: the **reconciler process**, which
performs the recovery the SRS assumes but assigns to no component, and the
**`audit_log` table**, which gives the replay audit record a place to live.

## Detailed Implementation Plan

The repository currently contains only requirements documentation. Every file
below is a creation; nothing is deleted. Paths are relative to the repository
root.

### Application

#### 1. `./pyproject.toml` (Create)

*   **Type / Scope**: Python project and tool configuration.
*   **Proposed Changes**: Declare dependencies (`fastapi`, `uvicorn`, `celery`,
    `sqlalchemy`, `asyncpg`, `alembic`, `pgvector`, `pydantic-settings`,
    `structlog`, `prometheus-client`, the OpenTelemetry packages, `httpx`,
    `python-multipart`) and tool settings for `ruff`, `mypy`, and `pytest`. The
    `redis` client is dropped: Celery reaches RabbitMQ through `kombu` and
    `amqp`, which are already transitive dependencies.
    **Rationale**: one pinned dependency surface; no drifting requirements file.

#### 2. `./app/config.py` (Create)

*   **Type / Scope**: Configuration.
*   **Proposed Changes**: A `Settings` class loaded from environment variables
    with defaults: `DATABASE_URL`, `BROKER_URL` (`amqp://`), `S3_ENDPOINT`,
    `S3_BUCKET`, `LEASE_SECONDS=900`, `HARD_TIME_LIMIT=600`,
    `SOFT_TIME_LIMIT=540`, `PUBLISH_CONFIRM_TIMEOUT_MS=250`, `MAX_ATTEMPTS=3`,
    `DISPATCH_STALE_SECONDS=120`, `RECONCILE_INTERVAL_SECONDS=2`,
    `EMBEDDING_MODEL`, `RERANK_TIMEOUT_SECONDS=5`, `API_TOKEN`.
    **Rationale**: NFR-MAINT-01, and the timing budget must be readable in one
    place instead of scattered across task decorators.

#### 3. `./app/models.py` (Create)

*   **Type / Scope**: SQLAlchemy models.
*   **Proposed Changes**: `Document`, `Job`, `Chunk` mapped to the schema in the
    Technical Plan. Include the `ck_jobs_status` CHECK constraint, `UNIQUE
    (file_hash)`, `UNIQUE (document_id, chunk_index)`, a partial index on
    `jobs (status, next_retry_at)` for the reconciler, an HNSW index on
    `chunks.embedding`, and a GIN index on `chunks.tsv`.
    **Rationale**: the constraints enforce the invariants in the database, not
    only in application code.

#### 4. `./app/schemas.py` (Create)

*   **Type / Scope**: Pydantic request and response models.
*   **Proposed Changes**: `UploadResponse(job_id, document_id, status,
    status_url)`, `JobStatusResponse(job_id, status, progress, error,
    chunk_count)`, `QueryRequest(question, document_ids=None, top_k=3)`,
    `QueryResponse(answer, sources[])`, `Source(chunk_id, document_id, snippet)`.
    **Rationale**: the API contract is written once and validated on both ends.

#### 5. `./app/services/job_state.py` (Create)

*   **Type / Scope**: Core state machine. This is the critical module.
*   **Proposed Changes**: The only code allowed to write `jobs.status`.
    Functions: `claim(session, job_id) -> Claim | None` executing the fenced
    claim and returning `Claim(epoch, attempts)`; `finish(session, job_id, epoch,
    chunk_count) -> bool`; `fail(session, job_id, epoch, error_class, message) ->
    bool`; `schedule_retry(session, job_id, epoch, error_class, message)`;
    `replay(session, job_id, operator, reason) -> bool`; `expire_exhausted(session)
    -> int`; `due_retries(session, limit) -> list[UUID]`. Every writer takes the
    epoch and returns `False` when the guard matches no row.
    **Rationale**: NFR-MAINT-02, and one module means the concurrency tests can
    target the invariant instead of hunting through routes and tasks.

#### 6. `./app/services/ingestion.py` (Create)

*   **Type / Scope**: Upload orchestration.
*   **Proposed Changes**: `stream_to_spool(upload, max_bytes) -> SpooledFile`
    reading in chunks and hashing while writing; `create_or_get_document(session,
    hash, filename, content_type, size) -> (Document, Job, bool)` using
    `INSERT ... ON CONFLICT (file_hash) DO NOTHING` followed by a read. Returns
    `created=False` for a duplicate with an existing terminal or active job.
    **Rationale**: idempotency is a single transactional decision; splitting the
    check from the insert is what allows two concurrent uploads to both succeed
    in creating a document.

#### 7. `./app/services/storage.py` (Create)

*   **Type / Scope**: S3 access.
*   **Proposed Changes**: `original_key(document_id)` returning
    `uploads/{document_id}/original`; `result_prefix(document_id)`;
    `put_original`, `get_original`, `put_results`, each raising a typed
    `StorageUnavailable`. No function accepts a user-supplied key.
    **Rationale**: removes the path-traversal surface in the SRS key format.

#### 8. `./app/services/dispatch.py` (Create)

*   **Type / Scope**: Outbox and broker publish.
*   **Proposed Changes**: `publish(job_id, confirm_timeout_ms)` sending a Celery
    message with the job id and correlation id in headers, with publisher
    confirms enabled and a return handler for unroutable messages; it returns
    `Published`/`Rejected` rather than raising. `dispatch_pending(session, limit)`
    selecting rows with `FOR UPDATE SKIP LOCKED`, publishing, then setting
    `dispatched_at` only for `Published`; `publish_due_retries(session, limit)`.
    **Rationale**: publish-then-mark is the ordering that turns a crash into a
    duplicate (harmless) instead of a lost job, and a returned message must not
    be recorded as dispatched.

#### 9. `./app/services/retrieval.py` (Create)

*   **Type / Scope**: Hybrid search and fusion.
*   **Proposed Changes**: `bm25(session, text, document_ids, k)`; `vector(session,
    embedding, document_ids, k)`; `fuse(rankings, k=60, limit=10)` implementing
    Reciprocal Rank Fusion over rank positions. Returns `Candidate(chunk_id,
    document_id, content, bm25_rank, vector_rank)`.
    **Rationale**: fusion is arithmetic and must be unit-testable without a
    database or an HTTP client.

#### 10. `./app/services/rerank.py` (Create)

*   **Type / Scope**: Cross-encoder reranking.
*   **Proposed Changes**: `rerank(question, candidates, timeout) -> list[Candidate]`
    calling the model endpoint under an `httpx` timeout; on timeout or error
    return the input order unchanged and increment `rerank_timeout_total`.
    **Rationale**: the degradation path is the requirement; making it explicit
    prevents it from becoming an exception handler that hides failures.

#### 11. `./app/services/generation.py` (Create)

*   **Type / Scope**: Answer synthesis and provenance.
*   **Proposed Changes**: `answer(question, contexts) -> QueryResponse`.
    Returns the fixed string `"No relevant information found in the documents"`
    when `contexts` is empty, without calling the model. Validates every cited
    `chunk_id` against the supplied set and drops unknown ids before returning.
    **Rationale**: the model cannot invent a citation that retrieval did not
    produce.

#### 12. `./app/services/audit.py` (Create)

*   **Type / Scope**: Audit trail for administrative actions.
*   **Proposed Changes**: `record(session, action, job_id, operator, detail)`
    writing to an `audit_log` table with timestamp and prior `last_error`.
    **Rationale**: replay currently overwrites the error it is meant to preserve;
    the audit row is where that value survives.

#### 13. `./app/api/deps.py` (Create)

*   **Type / Scope**: Route dependencies.
*   **Proposed Changes**: `require_bearer` rejecting a missing or wrong token
    with 401; `db_session`; `correlation_id` reading the incoming header or
    generating a UUID v4 and binding it to the log context.
    **Rationale**: NFR-SEC-01 and FR-OBS-01, applied uniformly rather than per
    route.

#### 14. `./app/api/routes_documents.py` (Create)

*   **Type / Scope**: Upload route.
*   **Proposed Changes**: `POST /v1/documents`. Validates content type and size
    before buffering beyond the limit; returns 400 with `UNSUPPORTED_FILE_TYPE`
    or `FILE_TOO_LARGE`; uploads to S3; inserts document and job in one
    transaction; best-effort publishes after commit; returns 202 with the
    SRS body shape plus `status_url`.
    **Rationale**: FR-ING-01 through FR-ING-05 in one request path.

#### 15. `./app/api/routes_jobs.py` (Create)

*   **Type / Scope**: Status route.
*   **Proposed Changes**: `GET /v1/jobs/{job_id}` joining job and document;
    returns 404 for an unknown id; maps internal states to the public five.
    **Rationale**: progress and error live on the attempt, so this route reads
    the job row, not the document row.

#### 16. `./app/api/routes_query.py` (Create)

*   **Type / Scope**: Retrieval route.
*   **Proposed Changes**: `POST /v1/query` embedding the question, running both
    branches, fusing, reranking, and generating. Validates `document_ids`
    against existing documents when supplied.
    **Rationale**: keeps the HTTP layer thin; all ordering lives in the services.

#### 17. `./app/api/routes_admin.py` (Create)

*   **Type / Scope**: Administrative route.
*   **Proposed Changes**: `POST /v1/admin/jobs/{job_id}/replay`. Rejects any
    status other than `failed` with 409; resets `status`, `attempts`,
    `lease_epoch`, and `next_retry_at`; writes an audit row; returns 202.
    **Rationale**: FR-STA-03, with the audit trail the SRS requires but its
    schema cannot store.

#### 18. `./app/api/routes_health.py` (Create)

*   **Type / Scope**: Health and metrics routes.
*   **Proposed Changes**: `GET /healthz` checking database connectivity and
    `GET /metrics` exposing the Prometheus registry without authentication.
    **Rationale**: scrapers cannot present a bearer token; documenting this as an
    exception is better than a metric endpoint that silently fails to scrape.

#### 19. `./app/main.py` (Create)

*   **Type / Scope**: Application entry point.
*   **Proposed Changes**: App factory, router registration, exception handlers
    mapping validation errors to the documented error codes, request middleware
    that sets `correlation_id`, and observability initialisation.
    **Rationale**: one wiring point so a new route cannot skip auth or tracing.

### Background processing

#### 20. `./app/tasks/celery_app.py` (Create)

*   **Type / Scope**: Celery configuration.
*   **Proposed Changes**: `broker_url` from `BROKER_URL`; `acks_late=True`,
    `prefetch_multiplier=1`, `task_reject_on_worker_lost=True`, `time_limit` and
    `soft_time_limit` from settings, `task_serializer="json"`,
    `accept_content=["json"]`, `task_ignore_result=True`,
    `worker_max_tasks_per_child=50`, explicit queues `ingestion` and `reconcile`
    declared with `x-queue-type: quorum`, and
    `broker_transport_options={"confirm_publish": true}`. No
    `visibility_timeout`: it is a Redis and SQS setting and has no effect on the
    AMQP transport.
    **Rationale**: the SRS block plus the three settings it omits that cause
    production incidents: memory growth in long-lived parser workers, unsafe
    deserialization, and lost publishes with no confirm.

#### 21. `./app/tasks/process_document.py` (Create)

*   **Type / Scope**: Worker task.
*   **Proposed Changes**: `process_document(job_id)`. Claims and exits early if
    the claim matches no row, incrementing `duplicate_delivery_total` when the
    job is still `processing` with a live lease; creates
    `/tmp/egm/{job_id}/{epoch}`; runs download, parse, chunk, embed, upload,
    persist with a span per stage; catches `SoftTimeLimitExceeded` and classified
    exceptions to call `schedule_retry` or `fail`; cleans the directory in
    `finally`; switches on the outcome of every epoch-guarded write and logs
    `stale_write_rejected` when one returns false.
    **Rationale**: FR-PRO-02 and FR-PRO-03, with the lease ordering and duplicate
    delivery path from the Technical Plan.

#### 22. `./app/tasks/reconcile.py` (Create)

*   **Type / Scope**: Reconciler task.
*   **Proposed Changes**: A beat task every `RECONCILE_INTERVAL_SECONDS` calling
    `dispatch_pending`, `publish_due_retries`, and `expire_exhausted`, each with
    its own span and duration metric; single-flight via
    `pg_try_advisory_lock(hash)` on the same connection, released in `finally`,
    which replaces the Redis lock now that Redis is gone.
    **Rationale**: this is the mechanism that makes broker loss survivable; the
    lock prevents several replicas from publishing the same batch.

#### 23. `./app/tasks/__init__.py` (Create)

*   **Type / Scope**: Package marker and task registration.
*   **Proposed Changes**: Import task modules so Celery discovers them.
    **Rationale**: avoids the "task not registered" failure at worker start.

### Observability

#### 24. `./app/observability/logging.py` (Create)

*   **Type / Scope**: Structured logging.
*   **Proposed Changes**: `configure_logging()` installing structlog with JSON
    output and a context processor merging `correlation_id`, `job_id`, and
    `stage`. Redacts the `Authorization` header.
    **Rationale**: FR-OBS-04 and NFR-SEC-03.

#### 25. `./app/observability/tracing.py` (Create)

*   **Type / Scope**: Distributed tracing.
*   **Proposed Changes**: `configure_tracing()` with an OTLP exporter; a
    `stage(name)` context manager creating a child span and setting
    `document_id` and `correlation_id` as attributes; Celery instrumentation
    using task headers for context propagation.
    **Rationale**: FR-OBS-02, including the propagation point the SRS omits.

#### 26. `./app/observability/metrics.py` (Create)

*   **Type / Scope**: Prometheus metrics.
*   **Proposed Changes**: Definitions for `documents_processed_total` (labels:
    `status` limited to `done` and `failed`), `parse_duration_seconds`,
    `embed_duration_seconds`, `queue_depth`, `dlq_size`,
    `retry_scheduled_total`, `stale_write_rejected_total`,
    `duplicate_delivery_total`, `rerank_timeout_total`, `reconcile_lag_seconds`; a
    background updater for the two gauges, reading `queue_depth` from the RabbitMQ
    management API rather than guessing from the table.
    **Rationale**: FR-OBS-03, with counters that cannot masquerade as gauges and a
    queue depth that reflects the broker, not the database.

### Packaging and deployment

#### 27. `./Dockerfile` (Create)

*   **Type / Scope**: Container image.
*   **Proposed Changes**: Multi-stage build, non-root user, no build toolchain in
    the final layer, `tini` as PID 1, one image used by API, worker, and
    reconciler with different commands.
    **Rationale**: NFR-SCAL-01; the same artifact runs every role.

#### 28. `./docker-compose.yml` (Create)

*   **Type / Scope**: Local and staging topology.
*   **Proposed Changes**: Services `api`, `worker`, `beat`, `postgres`
    (`pgvector/pgvector:pg16`), `rabbitmq`
    (`rabbitmq:3.13-management` with the management plugin, a health check on
    `rabbitmq-diagnostics -q ping`, and a named volume for the quorum queue
    data), `prometheus`, `grafana`; health checks throughout; the API waits on
    database readiness and the worker waits on broker readiness.
    **Rationale**: matches the SRS service list except for the broker, which the
    SRS specifies as Redis, and adds the reconciler process the SRS assumes but
    never names.

#### 29. `./docker/prometheus.yml` (Create)

*   **Type / Scope**: Scrape configuration.
*   **Proposed Changes**: Scrape `api:8000/metrics` at 10 s.
    **Rationale**: AC-08 depends on the metric being collected, not only exposed.

#### 30. `./.env.example` (Create)

*   **Type / Scope**: Configuration template.
*   **Proposed Changes**: Every variable from `config.py`, with the timing budget,
    a warning that `LEASE_SECONDS` must exceed `HARD_TIME_LIMIT`, and an
    `amqp://guest:guest@localhost:5672//` placeholder for `BROKER_URL`.
    **Rationale**: prevents the SRS's equal-value mistake from being reintroduced
    by copy-paste, and gives local startup a working broker URL that is explicitly
    a development credential.

#### 31. `./alembic.ini` (Create) and `./migrations/env.py` (Create)

*   **Type / Scope**: Migration tooling.
*   **Proposed Changes**: Alembic configured against the async engine and the
    model metadata.
    **Rationale**: schema changes are versioned, not applied by hand.

#### 32. `./migrations/versions/0001_initial.py` (Create)

*   **Type / Scope**: Initial migration.
*   **Proposed Changes**: `CREATE EXTENSION IF NOT EXISTS vector`; the three
    tables; the partial, HNSW, and GIN indexes; the `audit_log` table.
    **Rationale**: one reproducible statement of the schema the design depends on.

#### 33. `./README.md` (Create)

*   **Type / Scope**: Operator documentation.
*   **Proposed Changes**: Local startup, queue and exchange names, how to read
    queue depth from the RabbitMQ management UI, the state diagram, the timing
    budget, how to inspect failed jobs, and how replay works.
    **Rationale**: the DLQ is a query now; operators need the query, and the
    broker's own view is the only place queue depth is visible.

### Tests

#### 34. `./tests/conftest.py` (Create)

*   **Type / Scope**: Test fixtures.
*   **Proposed Changes**: Ephemeral Postgres with pgvector and RabbitMQ via
    containers; an `httpx` client bound to the app; fake parser, embedding, and
    S3 doubles; a clock helper.
    **Rationale**: the claim and lease tests need real database semantics, not a
    mocked session.

#### 35. `./tests/test_job_state_claim.py` (Create)

*   **Type / Scope**: Unit and concurrency tests.
*   **Proposed Changes**: Fifty concurrent claims on one job yield exactly one
    winner; a `queued` row with a live lease cannot be claimed; a row at
    `max_attempts` cannot be claimed; a stale epoch write affects zero rows; an
    expired `processing` lease can be re-claimed and increments the epoch.
    **Rationale**: these are the invariants the entire design rests on.

#### 36. `./tests/test_job_state_retry.py` (Create)

*   **Type / Scope**: Retry scheduling tests.
*   **Proposed Changes**: Transient failure sets `retrying` and `next_retry_at`;
    the reconciler republishes only after that time; a simulated worker death
    during backoff still results in a republish; permanent failure never
    schedules a retry.
    **Rationale**: proves the fix for the stuck-`retrying` failure.

#### 37. `./tests/test_ingestion_idempotency.py` (Create)

*   **Type / Scope**: Upload concurrency tests.
*   **Proposed Changes**: Two simultaneous uploads of identical bytes create one
    document and one job and return the same ids; a duplicate of a `done`
    document returns the original ids; a duplicate of a `failed` document
    returns the failed job rather than silently creating work.
    **Rationale**: FR-ING-02 under real concurrency, which a read-then-write
    cannot satisfy.

#### 38. `./tests/test_dispatch_outbox.py` (Create)

*   **Type / Scope**: Outbox tests.
*   **Proposed Changes**: A committed job whose publish is skipped is picked up by
    `dispatch_pending`; a broker that returns the message as unroutable leaves
    `dispatched_at` null and the next pass retries; a crash between publish and
    marker update produces a duplicate the claim rejects; `dispatched_at`
    prevents re-publishing every interval.
    **Rationale**: NFR-REL-04 and the SRS's forbidden inconsistent state, plus the
    failure mode `mandatory` publishing exists to catch.

#### 39. `./tests/test_retrieval.py` (Create)

*   **Type / Scope**: Retrieval unit tests.
*   **Proposed Changes**: RRF ordering on synthetic rankings; `document_ids`
    filtering applies to both branches; empty results produce the fixed answer
    without a model call; an unknown cited id is dropped from `sources`.
    **Rationale**: fusion and provenance are pure logic and cheap to pin down.

#### 40. `./tests/test_api.py` (Create)

*   **Type / Scope**: Route tests.
*   **Proposed Changes**: 401 without a token; 400 codes for type and size; 202
    body shape; 404 for unknown job; 409 for replay of a non-failed job; 503 on
    database unavailability.
    **Rationale**: the external contract, including the error codes clients
    branch on.

#### 41. `./tests/integration/test_pipeline.py` (Create)

*   **Type / Scope**: End-to-end integration.
*   **Proposed Changes**: Upload, dispatch, worker, status poll to `done`, then a
    query that returns a source from the ingested document.
    **Rationale**: AC-01 and AC-06 on a real stack.

#### 42. `./tests/integration/test_worker_crash.py` (Create)

*   **Type / Scope**: Recovery integration.
*   **Proposed Changes**: Kill the worker mid-parse with the lease still live;
    assert the requeued message finds a live lease, is acked without work, and
    increments `duplicate_delivery_total`. Then force the lease to expire and
    assert a second worker completes the job and the stale worker's write is
    rejected. Final state `done`, `attempts` equal to the number of claims, one
    chunk set.
    **Rationale**: AC-03, plus the fencing and duplicate-delivery properties that
    RabbitMQ's immediate redelivery depends on and the SRS never tests.

#### 43. `./tests/integration/test_failure_modes.py` (Create)

*   **Type / Scope**: Failure integration.
*   **Proposed Changes**: Storage returning 503 twice then succeeding produces
    `retrying` then `done` (AC-05); an encrypted PDF produces `failed` with
    `PasswordProtected` and no retry (AC-04); a job whose attempts are exhausted
    appears in the failed set and in `dlq_size` (AC-08).
    **Rationale**: the error taxonomy has three branches and each needs evidence.

#### 44. `./.github/workflows/ci.yml` (Create)

*   **Type / Scope**: Continuous integration.
*   **Proposed Changes**: Lint, type check, unit tests with a coverage floor of
    80% on `app/services`, integration tests in a container job, and a build of
    the image.
    **Rationale**: NFR-MAINT-03 needs a gate, not a statement.

### Verification Plan

*   **Build**: `docker compose build` succeeds; `uv sync` resolves without
    conflicts.
*   **Unit tests**: `pytest tests/ -m "not integration"`; the concurrency test in
    `test_job_state_claim.py` must run at least 20 iterations without a second
    winner.
*   **Static analysis**: `ruff check .`, `ruff format --check .`, `mypy app`.
*   **Coverage**: at least 80% line coverage on `app/services`, enforced in CI;
    overall coverage is reported but not gated.
*   **Integration**: `pytest tests/integration -m integration` against container
    Postgres and RabbitMQ.
*   **End-to-end**: `docker compose up`, upload a 50-page sample, poll to `done`,
    then query and check that each returned source id exists in `chunks`.
*   **Recovery drill**: kill the worker with a live lease, confirm
    `duplicate_delivery_total` increments and the job still completes; then kill
    it after expiry and confirm `stale_write_rejected_total` increments.
*   **Broker drill**: stop RabbitMQ, upload a document, confirm the row stays
    `queued` with `dispatched_at` null, restart the broker, and confirm the
    reconciler dispatches it without operator action.
*   **Failure drill**: point storage at a proxy that returns 503 for two
    attempts, confirm `retrying` is observable and the job reaches `done`.
