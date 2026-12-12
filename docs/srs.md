# Software Requirements Specification (SRS)
## Production-Grade Asynchronous Document Processing and Retrieval System

**Document Version**: 1.0
**Date**: 2026-12-10
**Status**: Initial Draft
**Classification**: Internal


## 1. Introduction

### 1.1 Purpose

This document defines the functional requirements, non-functional requirements, interface specifications, state machine design, and acceptance criteria for a production-grade asynchronous document processing and retrieval system. The intended audience is backend engineers, architects, DevOps engineers, and technical leads.

The core positioning of this system is to **upgrade document processing from a synchronous script into an observable, recoverable, horizontally scalable backend service**, distinguishing it from common RAG demonstration projects.

### 1.2 Scope

The system covers the following capability domains:

- **Document Ingestion**: Asynchronously receive user uploads, immediately return a job ID, and never block the request.
- **Asynchronous Processing**: Execute parsing, chunking, embedding, and other heavy operations via an independent Worker pool.
- **State Management**: Use PostgreSQL as the single source of truth, with atomic claim and lease recovery support.
- **Retrieval and Q&A**: A RAG pipeline based on hybrid retrieval (BM25 + vector) with reranking.
- **Observability**: Structured logging, distributed tracing, Prometheus metrics, and queue depth monitoring.

**Out of scope**: Frontend UI, model training, and development of the underlying parsing engine (mature third-party engines are used as black boxes).

### 1.3 Glossary

| Term | Definition |
|:---|:---|
| Document | The original file uploaded by the user (PDF, DOCX, etc.) and its derived processing results |
| Job | An execution instance of a document processing task, with a unique `job_id` and state |
| Worker | An independent process that pulls and executes Jobs from the task queue |
| Claim | The act of a Worker acquiring processing rights for a Job via an atomic SQL operation |
| Lease | The validity period of processing rights, after which another Worker may re-claim |
| DLQ | Dead Letter Queue, where tasks are parked after retries are exhausted |
| Hybrid Retrieval | A retrieval strategy fusing BM25 full-text search with vector semantic search |


## 2. Overall Description

### 2.1 Product Perspective

This system runs as an independent backend service, exposing a REST API externally. Internally, it consists of an API layer and a Worker layer. The API layer is lightweight, stateless, and CPU-bound. The Worker layer may be GPU-attached and executes parsing and embedding. The two are decoupled via Redis queues and PostgreSQL state tables.

### 2.2 Core Architecture Decisions

| Decision | Choice | Rationale |
|:---|:---|:---|
| API Framework | FastAPI | Async-native, seamless integration with the Celery ecosystem |
| Task Queue | Celery + Redis | Mature retry, priority, and queue routing; `acks_late` ensures crash recovery |
| State Store | PostgreSQL | Transactional guarantees, supports atomic `UPDATE ... RETURNING` claims |
| Object Storage | S3-compatible storage | Separates file bytes from the database, supports large files and lifecycle policies |
| Vector Store | PGVector (PostgreSQL extension) | Co-located with the state database, avoids cross-database synchronization |
| Retrieval Strategy | Hybrid (BM25 + vector) + Rerank | Enterprise-grade recall significantly better than single-mode retrieval |
| Observability | OpenTelemetry + Prometheus + Structlog | Full-chain tracing and quantitative monitoring |

### 2.3 User Roles

| Role | Permissions |
|:---|:---|
| API Client | Upload documents, query job status, execute retrieval Q&A |
| Operations Admin | View metric dashboards, inspect DLQ, trigger manual replay |
| System (Worker) | Claim Jobs, update status, upload results, report metrics |


## 3. Functional Requirements

### 3.1 Document Ingestion (FR-ING)

**FR-ING-01 File Upload Reception**

The system **shall** accept `POST /v1/documents` requests with multipart files and metadata (filename, content type).

- Validate file type: only `application/pdf` and `application/vnd.openxmlformats-officedocument.wordprocessingml.document` are allowed.
- Validate file size: no more than 100 MB.
- On validation failure, return HTTP 400 with a clear error code (`UNSUPPORTED_FILE_TYPE`, `FILE_TOO_LARGE`).

**FR-ING-02 Content Hashing and Idempotency Check**

The system **shall** compute the SHA-256 hash of the file immediately upon reception.

- If a Document with the same `file_hash` and status `done` already exists in PostgreSQL, return the existing `document_id` and `job_id` without creating a new task.
- If the same hash exists but status is `queued` or `processing`, return the existing `job_id`.
- If no match exists, proceed with creation.

**FR-ING-03 Object Storage Persistence**

The system **shall** upload the original file to S3-compatible storage at path `uploads/{document_id}/{original_filename}`.

- On upload failure, return HTTP 503 and do not create a Job record.
- On success, record the `s3_key` in PostgreSQL.

**FR-ING-04 Task Enqueue and Immediate Response**

The system **shall** create a Job record (status `queued`) and dispatch the processing task to the `ingestion` queue via Celery.

- On successful dispatch, return HTTP **202 Accepted** with body `{job_id, document_id, status: "queued", status_url}`.
- The API request processing time (from reception to response, excluding S3 upload time) **shall** have a P99 of no more than 500 ms.

**FR-ING-05 Transactional Enqueue Guarantee**

The system **shall** use the transactional outbox pattern or `transaction.on_commit` to ensure that once the Job record is visible in the database, the Celery task is eventually dispatched. A permanent inconsistent state where "the database has a record but the queue has no task" is not permitted.

### 3.2 Asynchronous Processing (FR-PRO)

**FR-PRO-01 Atomic Claim**

After fetching a task from the queue, the Worker **shall** atomically claim the Job via the following SQL:

```sql
UPDATE documents
SET status = 'processing',
    attempts = attempts + 1,
    lease_expires_at = now() + interval '10 minutes',
    started_at = now()
WHERE id = :document_id
  AND status NOT IN ('done', 'failed')
  AND (lease_expires_at IS NULL OR lease_expires_at < now())
RETURNING id;
```

- If `RETURNING` is empty, the Worker **shall** skip the task and not reprocess it.
- On successful claim, the Worker obtains the lease for that Job.

**FR-PRO-02 Processing Pipeline**

The Worker **shall** execute the following sequential steps:

1. Download the file from S3 to local temp path `/tmp/{document_id}`.
2. Invoke the parsing engine (MinerU / Docling) to extract structured content (Markdown + metadata).
3. Chunk the parsed result (semantic chunking, target 512–1024 tokens per chunk).
4. Upload parsed results (Markdown, chunk JSON) to S3 at `results/{document_id}/`.
5. Update PostgreSQL status to `done`, recording `finished_at` and `chunk_count`.

**FR-PRO-03 Error Classification and Retry Strategy**

The Worker **shall** handle errors differentially based on type:

| Error Type | Example | Action |
|:---|:---|:---|
| Transient | S3 `503`, parsing engine timeout, network blip | Set status `retrying`, call `self.retry(countdown=2^attempts)` |
| Permanent | Encrypted PDF, unsupported format, `MemoryError` | Set status `failed`, record `last_error`, no retry |
| Retries Exhausted | `attempts >= max_attempts` (default 3) | Set status `failed`, task moves to DLQ |

**FR-PRO-04 Lease Timeout Recovery**

If a Worker crashes during the lease period, after `lease_expires_at` expires, another Worker **shall** be able to re-acquire the Job via atomic claim.

- If `attempts` already exceeds `max_attempts` at re-claim time, the Job **shall** be set directly to `failed`.
- Default lease duration is 10 minutes, configurable via the `LEASE_DURATION_SECONDS` environment variable.

**FR-PRO-05 Celery Production Configuration**

The Celery application **shall** include the following mandatory configuration:

```python
task_acks_late = True
worker_prefetch_multiplier = 1
task_reject_on_worker_lost = True
task_time_limit = 600
task_soft_time_limit = 540
broker_transport_options = {"visibility_timeout": 3600}
```

### 3.3 Retrieval and Q&A (FR-RET)

**FR-RET-01 Hybrid Retrieval**

The system **shall** execute both BM25 full-text search and PGVector vector search for user queries, fusing the two result sets using Reciprocal Rank Fusion (RRF, k=60).

- Each retrieval path returns Top-50 candidates.
- After RRF fusion, retain Top-10.
- Retrieval latency P95 **shall** not exceed 200 ms (at million-chunk scale).

**FR-RET-02 Reranking**

The system **shall** invoke a Cross-Encoder reranking model on the fused Top-10 candidates, retaining Top-3 as the final context sent to the LLM.

- Reranking timeout **shall** be set to 5 seconds; on timeout, skip reranking and use the original RRF ordering.

**FR-RET-03 Generation and Provenance**

The system **shall** attach the `chunk_id`, `document_id`, and original text snippet for each cited source when the LLM generates an answer.

- If retrieval results are empty, the system **shall** return the fixed response `"No relevant information found in the documents"` without invoking the LLM.

### 3.4 State Management (FR-STA)

**FR-STA-01 State Definitions**

Job states **shall** be strictly limited to the following set:

| State | Meaning | Terminal |
|:---|:---|:---|
| `queued` | Enqueued, awaiting Worker | No |
| `processing` | Worker has claimed and is executing | No |
| `retrying` | Awaiting backoff retry after a transient error | No |
| `done` | Processing succeeded, results persisted | Yes |
| `failed` | Retries exhausted or permanent error | Yes |

**FR-STA-02 State Transition Constraints**

The system **shall** reject any state transition originating from `done` or `failed` (except manual replay, see FR-STA-03).

**FR-STA-03 Manual Replay**

The system **shall** provide the admin endpoint `POST /v1/admin/jobs/{job_id}/replay`.

- Only permitted for Jobs in `failed` status.
- After execution, reset status to `queued` and `attempts` to 0.
- The operation **shall** record an audit log (operator, timestamp, original `last_error`).

### 3.5 Observability (FR-OBS)

**FR-OBS-01 Correlation ID Propagation**

The system **shall** generate a `correlation_id` (UUID v4) upon API request reception and inject it into:

- The `correlation_id` column of the PostgreSQL `documents` table.
- Celery task headers.
- All structured log lines.
- All OpenTelemetry span attributes.

**FR-OBS-02 Distributed Tracing**

The system **shall** create at least the following spans for each document processing task:

```
document.process (root)
├── s3.download
├── parse.execute
├── chunk.split
├── s3.upload_result
└── status.update
```

Spans **shall** include attributes: `document_id`, `correlation_id`, `stage`, `duration_ms`.

**FR-OBS-03 Prometheus Metrics**

The system **shall** expose a `/metrics` endpoint containing the following metrics:

| Metric Name | Type | Description |
|:---|:---|:---|
| `documents_processed_total` | Counter | Differentiated by `status` label |
| `parse_duration_seconds` | Histogram | Parsing phase duration |
| `queue_depth` | Gauge | Differentiated by queue name |
| `dlq_size` | Gauge | Number of tasks in DLQ |
| `celery_tasks_total` | Counter | Differentiated by `task_name` and `status` |

**FR-OBS-04 Structured Logging**

All logs **shall** be output in JSON format with fields: `timestamp`, `level`, `correlation_id`, `document_id`, `stage`, `message`, `duration_ms` (where applicable).


## 4. Non-Functional Requirements

### 4.1 Performance

| ID | Requirement | Target |
|:---|:---|:---|
| NFR-PERF-01 | API upload response time (P99, excluding S3 upload) | ≤ 500 ms |
| NFR-PERF-02 | Single-document end-to-end processing time (P95, 50-page PDF) | ≤ 120 s |
| NFR-PERF-03 | Hybrid retrieval latency (P95, million-chunk scale) | ≤ 200 ms |
| NFR-PERF-04 | Status query API response time (P99) | ≤ 50 ms |

### 4.2 Reliability

| ID | Requirement |
|:---|:---|
| NFR-REL-01 | After a Worker crash, tasks **shall** automatically recover after lease expiry without manual intervention |
| NFR-REL-02 | Duplicate task deliveries **shall** be rejected by the atomic claim mechanism, producing no duplicate processing |
| NFR-REL-03 | The system **shall** guarantee at-least-once delivery semantics, combined with idempotent processing to achieve exactly-once effects |
| NFR-REL-04 | When PostgreSQL is unavailable, the API **shall** return 503 without losing received files (files are already in S3) |

### 4.3 Scalability

| ID | Requirement |
|:---|:---|
| NFR-SCAL-01 | API nodes and Worker nodes **shall** scale horizontally independently |
| NFR-SCAL-02 | Worker queues **shall** be separated by task type (at minimum two queues: `ingestion` and `embedding`) |
| NFR-SCAL-03 | Adding new Worker instances **shall** require no configuration changes for automatic consumption |

### 4.4 Security

| ID | Requirement |
|:---|:---|
| NFR-SEC-01 | All API endpoints **shall** require Bearer Token authentication |
| NFR-SEC-02 | The transport layer **shall** enforce TLS 1.2+ |
| NFR-SEC-03 | Sensitive data (file contents) **shall not** be written to logs; only filenames and hashes are permitted in logs |
| NFR-SEC-04 | S3 buckets **shall** enable server-side encryption (SSE-S3 or SSE-KMS) |

### 4.5 Maintainability

| ID | Requirement |
|:---|:---|
| NFR-MAINT-01 | All configuration items **shall** be injected via environment variables, not hardcoded |
| NFR-MAINT-02 | State transition logic **shall** be centralized in a single service class, not scattered across routes and task code |
| NFR-MAINT-03 | Critical paths (claim, status update) **shall** have unit test coverage of at least 80% |


## 5. External Interface Requirements

### 5.1 API Endpoint Specifications

| Method | Path | Description | Success Response |
|:---|:---|:---|:---|
| POST | `/v1/documents` | Upload document | 202 `{job_id, document_id, status_url}` |
| GET | `/v1/jobs/{job_id}` | Query job status | 200 `{job_id, status, progress, error}` |
| POST | `/v1/query` | Retrieval Q&A | 200 `{answer, sources[]}` |
| GET | `/metrics` | Prometheus metrics | 200 text/plain |
| POST | `/v1/admin/jobs/{job_id}/replay` | Manual replay of failed job | 202 `{job_id, status}` |

### 5.2 Data Store Interfaces

**PostgreSQL Core Table: `documents`**

| Column | Type | Constraint |
|:---|:---|:---|
| `id` | UUID | PK |
| `file_hash` | TEXT | NOT NULL, INDEX |
| `correlation_id` | UUID | NOT NULL |
| `status` | TEXT | CHECK IN (5 states) |
| `attempts` | INT | DEFAULT 0 |
| `max_attempts` | INT | DEFAULT 3 |
| `lease_expires_at` | TIMESTAMPTZ | NULLABLE |
| `last_error` | TEXT | NULLABLE |
| `s3_key` | TEXT | NOT NULL |
| `created_at` | TIMESTAMPTZ | DEFAULT now() |
| `started_at` | TIMESTAMPTZ | NULLABLE |
| `finished_at` | TIMESTAMPTZ | NULLABLE |

**Critical Index**:
```sql
CREATE INDEX idx_documents_claim
ON documents (status, lease_expires_at)
WHERE status IN ('queued', 'retrying');
```

### 5.3 Queue Interfaces

| Queue Name | Purpose | Concurrency Recommendation |
|:---|:---|:---|
| `ingestion` | Document parsing and chunking | GPU-bound, sized by GPU count |
| `embedding` | Vector generation (if async) | API-bound, higher concurrency |
| `dlq` | Failed task parking | Not consumed; for manual inspection |


## 6. State Machine Detailed Specification

### 6.1 State Transition Diagram

```
[Upload] → queued
            │
            │ Worker atomic claim succeeds
            ▼
        processing
         │        │
         │        │ Transient error
         │        ▼
         │    retrying ──backoff expires──→ queued
         │
         │ Success
         ▼
        done (terminal)

         │ Permanent error / retries exhausted
         ▼
        failed (terminal) ──manual replay──→ queued
```

### 6.2 Transition Trigger Table

| Current State | Trigger Event | Target State | Atomic Operation |
|:---|:---|:---|:---|
| `queued` | Worker claim succeeds | `processing` | `UPDATE ... WHERE status NOT IN ('done','failed') AND lease_expires_at < now()` |
| `processing` | Processing succeeds | `done` | `UPDATE SET status='done', finished_at=now()` |
| `processing` | Transient error | `retrying` | `UPDATE SET status='retrying', last_error=...` then `self.retry()` |
| `processing` | Permanent error | `failed` | `UPDATE SET status='failed', last_error=...` |
| `processing` | Lease expired, re-claimed by another Worker | `processing` | Same claim SQL, `attempts` incremented |
| `retrying` | Celery re-dispatches, Worker claim succeeds | `processing` | Same claim SQL |
| `failed` | Admin replay | `queued` | `UPDATE SET status='queued', attempts=0 WHERE status='failed'` |


## 7. Acceptance Criteria

| ID | Scenario | Pass Condition |
|:---|:---|:---|
| AC-01 | Normal PDF upload | Returns 202; polling status shows `queued` → `processing` → `done` |
| AC-02 | Duplicate upload of same file | Second request returns the same `job_id`, no new task created |
| AC-03 | Worker killed during `processing` | After lease expiry, a new Worker re-claims and completes; final state `done` |
| AC-04 | Encrypted PDF upload | Status becomes `failed`, `last_error` contains `PasswordProtected`, no retry |
| AC-05 | Simulated S3 transient unavailability | Status briefly becomes `retrying`, recovers to `processing` → `done` after backoff |
| AC-06 | Hybrid retrieval query | Returned `sources` contain both keyword-matched and semantically matched chunks |
| AC-07 | Trace completeness | A document processing trace contains at least 5 spans, `correlation_id` throughout |
| AC-08 | DLQ alerting | `dlq_size` metric becomes > 0 within 10 seconds of a task entering the DLQ |


## 8. Appendix: Reference Configuration

### 8.1 Celery Production Configuration Snippet

```python
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    task_time_limit=600,
    task_soft_time_limit=540,
    broker_transport_options={"visibility_timeout": 3600},
    broker_connection_retry_on_startup=True,
    task_default_queue="ingestion",
)
```

### 8.2 Docker Compose Service List

| Service | Image | Port | Description |
|:---|:---|:---|:---|
| `api` | Self-built | 8000 | FastAPI |
| `worker` | Self-built | — | Celery Worker (different startup command) |
| `postgres` | `postgres:16` | 5432 | State + vector storage |
| `redis` | `redis:7` | 6379 | Broker |
| `prometheus` | `prom/prometheus` | 9090 | Metrics collection |
| `grafana` | `grafana/grafana` | 3000 | Visualization |


**End of Document**
