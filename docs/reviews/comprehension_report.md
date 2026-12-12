# Comprehension Report — Asynchronous Document Processing and Retrieval Service

> Transcribed verbatim by the orchestrator. The reviewer session had read-only tools.

**Target:** `docs/designs/asynchronous-document-processing.md`
**Ranges audited:** 1–693 (feature) and 694–939 (detailed), extended to 1157 because the detailed plan continues past line 939.
**Linked context read:** `docs/srs.md` (433 lines)
**Mode:** REVIEW (naive reader, zero institutional context)

## What this proposes

The design converts document ingestion from a blocking in-request script into a durable backend workload. An API accepts a PDF/DOCX upload, hashes it, stores the bytes in S3, writes one immutable `documents` row plus one `jobs` row in a single PostgreSQL transaction, and returns 202 with `job_id`, `document_id`, `status_url`. Publishing a job id to RabbitMQ quorum queues is best-effort at request time; a reconciler loop is the guarantee. A worker consumes the message, claims the job with an epoch-fenced `UPDATE`, downloads the file, parses it (MinerU or Docling), chunks it, embeds the chunks, uploads artifacts, upserts chunk rows, and marks the job `done` while presenting its lease epoch as a fencing token. A separate query endpoint embeds the question, runs BM25 and vector search (top 50 each), fuses them with Reciprocal Rank Fusion (k=60), reranks the top 10 under a 5-second budget, and sends the top 3 to an LLM, validating every cited `chunk_id` against the retrieved set. Failed jobs are replayed through an admin endpoint that records prior state in an `audit_log`. The detailed plan then lists 44 files to create, with per-module responsibilities, tests, CI, and an operator verification plan.

## How the existing system works, per this document

Document processing currently runs inside the upload request itself, so a 50-page PDF blocks the HTTP connection for minutes; a client timeout cancels work already paid for, a restart leaves no record of what was half-done, and there is no way to ask "where is my document" or "why did it fail" short of reading logs. The SRS this design succeeds fixes the outward contract — 202 responses, a `job_id`, `GET /v1/jobs/{job_id}`, lease-based recovery, hybrid retrieval — but defines only a single `documents` table that holds `status`, `attempts`, `lease_expires_at` and `last_error` on the file row, claims work on `documents` by `document_id`, and uses Celery with Redis, a `transaction.on_commit`/outbox dispatch guarantee, `self.retry(countdown=2^attempts)` for transient errors, a 10-minute lease equal to a 600 s hard time limit, `visibility_timeout = 3600`, a non-unique `file_hash` index, an object key of `uploads/{document_id}/{original_filename}`, and an unconsumed `dlq` queue. The repository today contains only requirements documentation, so every file in the detailed plan is a new creation.

---

## Findings

### 1. Severity: Blocker
**Affected scope:** "Data model", lines 195–197 and 211; claim SQL 270–286; replay 144–147 and 261–263; CUJ 2 line 107; CUJ 4 lines 125–127.

**Discrepancy Description & Rationale:** The data model states two incompatible things about what a row means. Line 195–197 says "One document is uploaded once; one job is one attempt to process it. Retries and replay create new attempts, not new documents," and line 211 labels `jobs` as "one row per attempt." But the claim statement increments `attempts` on the *same* `jobs` row (`attempts = attempts + 1`), replay resets `attempts` on the *same* row, CUJ 2 defines `attempts` as "the number of claims," and CUJ 4 promises "no second job is created." A naive implementer who takes "one row per attempt" literally will create a new job row per retry/replay, which breaks the stable `job_id` returned at upload, breaks `GET /v1/jobs/{job_id}` for anything after the first attempt, and directly contradicts CUJ 4 and CUJ 6. The design never says "one job row accumulates attempts," which is the only reading consistent with the SQL. This is the document's central structural claim and it is stated wrongly.

### 2. Severity: Blocker
**Affected scope:** "Components" line 159–160; "Dispatch" 325–327; "Timing budget" 398–412; "Claim and fencing" 303–311; reconciler task 922–931; CUJ 2 lines 98–109; Goal 2 lines 59–61.

**Discrepancy Description & Rationale:** The recovery story for a dead worker does not close. CUJ 2 and the Timing Budget both assert "the lease then expires and the reconciler republishes," and line 412 repeats it. But the reconciler's specified functions cover only three cases: `dispatch_pending` ("selects `queued`/`retrying` rows whose `dispatched_at` is null or older than two minutes," line 326), `publish_due_retries` (retrying rows), and `expire_exhausted` (rows at `attempts >= max_attempts` whose lease has expired). A worker killed mid-parse leaves the row in `processing` with `attempts < max_attempts` and an expired lease — a state no listed function selects, republishes, or transitions. Line 159's "expires stale leases" is never defined, and no `expire_leases` function exists in the module list. Because the claim only runs when a message arrives, the row can sit in `processing` forever with no work and no failure. Goal 2 compounds the omission by scoping the guarantee to "every row in `queued` or `retrying`," which is precisely the rows that do not need it. A reader cannot determine which component performs the recovery the document repeatedly promises.

### 3. Severity: Major
**Affected scope:** "Claim and fencing" predicate lines 280–283; "Error handling" row 388; `schedule_retry` in 745–755; replay in 143–147 and 865–872; claim comment 288–293.

**Discrepancy Description & Rationale:** The document never says that retry and replay clear `lease_expires_at`, and its own claim predicate makes that omission consequential. The predicate requires `lease_expires_at IS NULL OR lease_expires_at < now()` for both `queued` and `retrying` rows — a deliberate change the document highlights. A worker that fails transiently at minute 2 has a lease valid until minute 15; `schedule_retry` sets `retrying` and `next_retry_at = now() + 2^attempts × 10s` (20 s or 40 s at `max_attempts = 3`) but is never described as clearing the lease. The reconciler republishes at `next_retry_at`, the worker's claim matches no row, and the message is acknowledged and discarded as a duplicate delivery; the job only becomes claimable again when the 15-minute lease lapses. The same applies to replay: a job that failed at minute 2 while holding a 15-minute lease is set to `queued` with a live lease and cannot be claimed until that lease expires. The elaborate Postgres-owned backoff therefore does not govern retry timing as written — the lease does. One sentence stating that retry/replay clears `lease_expires_at` would close this; the test plan (items 36 and 38) does not test it either.

### 4. Severity: Major
**Affected scope:** `jobs.status` line 217; `routes_jobs.py` line 852–855; CUJ 6 line 146–147; `ck_jobs_status` line 729–730.

**Discrepancy Description & Rationale:** Line 217 says the status column has "five states, CHECK constraint" without listing them; the five values appear only in the SRS (FR-STA-01), which is linked at line 640. Worse, line 853 says the status route "maps internal states to the public five," implying an internal set distinct from the public set — but every state used anywhere in the design (`queued`, `processing`, `retrying`, `done`, `failed`) is one of the SRS's five. Either there is a mapping the document never enumerates, or the phrase is vacuous and there is no mapping. A naive implementer cannot tell whether to build a translation table. The five-value list should appear inline at line 217.

### 5. Severity: Major
**Affected scope:** `stage` and `progress` columns (218, 228); CUJ 1 lines 93–96; `JobStatusResponse` line 740; `routes_jobs.py` line 854; worker pipeline steps 361–370; `job_state.py` function list 748–756.

**Discrepancy Description & Rationale:** CUJ 1 promises polling shows `processing` "with a `stage`" and the status response carries `progress`, and line 854 says "progress and error live on the attempt." But the eight worker pipeline steps never write `stage` or `progress`, and `job_state.py` — declared the only module allowed to write `jobs.status` — exposes no function that updates either column. Nothing states at which points `progress` advances (0–100 "coarse") or which of `parse`/`chunk`/`embed`/`persist`/`done` is current. The externally promised observability therefore has no producer in the plan.

### 6. Severity: Major
**Affected scope:** "Observability" 445–459; `metrics.py` item 26 lines 958–969; Prometheus scrape config item 29 line 994–998.

**Discrepancy Description & Rationale:** Most listed metrics are emitted by the worker process (`documents_processed_total`, `parse_duration_seconds`, `chunk_count`, `embed_duration_seconds`, `retry_scheduled_total`, `stale_write_rejected_total`, `duplicate_delivery_total`), but the only scrape target specified is `api:8000/metrics`, and the only deployment described is one image run with different commands. Nothing explains how counters living in worker process memory reach the API's registry — no multiprocess mode, no Pushgateway, no worker metrics endpoint, no scrape entry. AC-08 in the SRS depends on `dlq_size` being collected, and the verification plan repeats that dependency without resolving the transport. The same gap affects the two gauges: item 26 describes "a background updater for the two gauges, reading `queue_depth` from the RabbitMQ management API," but not which process hosts that updater or at what interval.

### 7. Severity: Major
**Affected scope:** Diagram line 190; config item 2 lines 716–721; `rerank.py` item 10 lines 803–810; `generation.py` item 11 lines 812–820; retrieval path 422–432.

**Discrepancy Description & Rationale:** The query pipeline depends on three external model services — an embedding model (for both chunks and queries), a cross-encoder reranker (described as running "on CPU," implying a service this project hosts), and an LLM for answer synthesis. None of these is in the component list ("Four runnable processes"), and the config surface contains only `EMBEDDING_MODEL` and `RERANK_TIMEOUT_SECONDS`: there is no embedding endpoint, no reranker URL or model name, and no LLM provider, model, endpoint, key, or timeout anywhere in the document. `rerank` "calls the model endpoint" without saying which. A reader cannot tell whether these are third-party APIs or in-cluster services, nor how to configure them, out of scope for the same reason the reader is told the parser is a black box — but no such exclusion is stated for models.

### 8. Severity: Major
**Affected scope:** "Error handling" table rows 390–391; Celery config item 20 lines 895–903; reconciler republish 922–931.

**Discrepancy Description & Rationale:** Two error classes are retried "on the heavy queue" and "with a higher-memory queue route," but the Celery configuration declares exactly two queues, `ingestion` and `reconcile`, both with `x-queue-type: quorum`. No heavy or high-memory queue is declared, sized, or routed to, and no mechanism is described for selecting a different queue at retry time — the reconciler republish path sends only a job id, with no routing hint and no column to store one. Additionally, the `SoftTimeLimitExceeded` row says "retry once … second occurrence `failed`," but never says how that one-shot rule interacts with `attempts`/`max_attempts`, which are the only counters the claim predicate consults. The reader is given an action they cannot implement from the plan.

### 9. Severity: Major
**Affected scope:** Upload route item 14 lines 842–847; `create_or_get_document` item 6 lines 762–769; CUJ 4 lines 120–127; artifact ordering 372–374.

**Discrepancy Description & Rationale:** The upload path validates, uploads to S3, then inserts with `INSERT ... ON CONFLICT (file_hash) DO NOTHING` and reads back. In the concurrent-duplicate case CUJ 4 describes ("possibly concurrently from two connections"), both requests pass hashing and dedupe only at insert time, so both have already written an object to `uploads/{their_own_document_id}/original`. The loser discovers the conflict only after its upload, returns the winner's `document_id`, and leaves an S3 object that no `documents` row references; its `s3_key` is never stored, and no cleanup path is specified (the "orphan objects" note at line 372 covers only result artifacts between upload and commit). The document promises exactly one document row and no second job but says nothing about the second object it creates. Either the dedupe check must precede the transfer or the orphan must be acknowledged.

### 10. Severity: Major
**Affected scope:** `chunks` table line 243; retrieval path line 423; `retrieval.bm25` item 9 lines 796–799; CUJ 5 line 134; AC-06 in the SRS.

**Discrepancy Description & Rationale:** The design specifies "BM25 top 50 (GIN, tsv)" and a `tsv TSVECTOR` generated column with a GIN index "for BM25," and `bm25(session, text, document_ids, k)` is listed as a service function. PostgreSQL's full-text search ranks with `ts_rank`/`ts_rank_cd`; it does not implement BM25, whose scoring requires term frequencies, document frequencies, a global corpus size and `k1`/`b` parameters that a GIN index does not expose. A naive implementer reading this document will attempt BM25 scoring over a `tsvector` and find no such function; the document never says whether an extension (e.g. ParadeDB/pg_search) is assumed or whether "BM25" is used loosely to mean `ts_rank_cd`. Because keyword-vs-semantic recall is an acceptance criterion, the mechanism needs to be named precisely.

### 11. Severity: Major
**Affected scope:** "Components" 153–160 vs "Recovery depends on one reconciler loop" 625–627 and "Cost and operations" 633–634; Celery queues line 899–900; reconciler task 922–931; `docker-compose.yml` item 28 lines 981–992; `Dockerfile` item 27 line 978.

**Discrepancy Description & Rationale:** The deployment topology of the reconciler is ambiguous in four places at once. "Components" lists three runnable processes but announces "four runnable processes"; the reconciler is "a single leader-elected loop, or a Celery beat task" (an unresolved `or`); the Celery config declares a `reconcile` queue but never says which process consumes it; the Dockerfile says one image runs as "API, worker, and reconciler with different commands," while the compose file lists `api`, `worker`, `beat` and no `reconciler` service at all; and the operations section counts "the reconciler and beat" as two more processes. A reader cannot determine whether the reconciler is a separate worker container, a task on the ordinary worker piggybacking on beat's schedule, or a standalone loop — yet the entire durability guarantee rests on it, and line 626 warns that if it stops nothing republishes.

### 12. Severity: Nit
**Affected scope:** Overview line 25–26 vs Components line 153.

**Discrepancy Description & Rationale:** The diagram is described as showing "four runnable components, the two stores," while the Components section says "Four runnable processes share three data stores" (PostgreSQL, RabbitMQ, S3). The store count contradicts itself, and the fourth process is never named in the Components list.

### 13. Severity: Nit
**Affected scope:** CUJ 1 line 93; `UploadResponse` line 739–740; upload route item 14 line 846.

**Discrepancy Description & Rationale:** `status_url` is returned everywhere but never defined — absolute or relative, and pointing to which endpoint (presumably `GET /v1/jobs/{job_id}`). Item 14 also says the route "returns 202 with the SRS body shape plus `status_url`," although the SRS body (`{job_id, document_id, status, status_url}`) already contains `status_url`, so "plus" describes no actual addition.

### 14. Severity: Nit
**Affected scope:** Rationales throughout the detailed plan, e.g. lines 722–723, 734, 836, 919–920, 947, 968, 979, 1005–1006, 1097–1098.

**Discrepancy Description & Rationale:** Requirement identifiers (`NFR-MAINT-01`, `FR-OBS-04`, `AC-08`, `NFR-SCAL-01`) are used as the sole justification for design choices, but their text exists only in `docs/srs.md`, which appears once under "Additional Resources" at line 640 — after 640 lines of document that already invoke those IDs (first at line 447). A reader evaluating whether a rationale holds must leave the document to look up each ID's requirement.

### 15. Severity: Nit
**Affected scope:** `chunks.tsv` line 243; chunking step 4 line 364.

**Discrepancy Description & Rationale:** `tsv` is "generated" but the generating expression, source column, and text-search configuration (language) are never stated, which matters because BM25 quality depends on the config. Chunking specifies "512–1024 tokens with overlap" but never the overlap amount, so `chunk_count`, `token_count`, and the guarantee of a dense `chunk_index` sequence cannot be reproduced from the document.

### 16. Severity: Nit
**Affected scope:** CUJ 5 line 134; `retrieval.fuse` line 797; AC-06 in the SRS.

**Discrepancy Description & Rationale:** Fusion is called "arithmetic" and "implementing Reciprocal Rank Fusion," and CUJ 5 pins `k=60`, but the document never gives the fusion formula or says what `k` does. An implementer must consult outside sources to satisfy an acceptance criterion, and the choice of 60 is asserted without justification.

### 17. Severity: Nit
**Affected scope:** `chunks.embedding VECTOR(1536)` line 241 vs `EMBEDDING_MODEL` line 721; `embed_model` line 242; open question 487–489.

**Discrepancy Description & Rationale:** The column fixes a 1536-dimension vector while the model name is configuration, with no statement that the configured model must produce 1536 dimensions or how a dimension change is migrated. `embed_model` records which model produced a vector, but neither retrieval branch filters by it, so after a model change the vector index would mix incomparable embeddings. The open question covers re-embedding but not this consequence.

### 18. Severity: Nit
**Affected scope:** Test fixtures item 34 line 1040; lease tests item 35 lines 1047–1050.

**Discrepancy Description & Rationale:** The fixtures include "a clock helper," but every lease decision in the design is evaluated by PostgreSQL `now()` inside SQL predicates (`lease_expires_at < now()`), not by an application clock. A naive reader cannot see how a test clock influences those statements, so the intended lease-expiry test technique is unexplained.

---

**Finding count: 18** (2 Blocker, 9 Major, 7 Nit)
