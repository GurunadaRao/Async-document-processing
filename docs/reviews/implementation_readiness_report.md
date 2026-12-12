# Implementation Readiness Report — Stage 9

**Target:** `docs/designs/asynchronous-document-processing.md` (lines 694–1157)
**Scope:** `## Detailed Implementation Plan` to end of file — sections Application (700), Background processing (890), Observability (939), Packaging and deployment (971), Tests (1033), Verification Plan (1136)
**Standards:** `docs/reviews/standards/implementation-readiness-standard.md`; `docs/reviews/standards/feature-spec-standard.md`
**Context:** `docs/reviews/critic_report.md` (C-01…C-10), `docs/reviews/intermediate_zoom_out_report.md`

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-implementation-readiness` | completed |
| `egm-codebase-details` | completed |
| `egm-style` | completed |

Raw findings: 24 + 27 + 21 = 72. Consolidated to 41 after deduplication (10 blockers, 23 majors, 8 nits).

## Verdict

The plan is a file manifest, not an implementation plan. It names 44 files and one line of intent each, then stops at the boundary where execution starts: no SQL for the three state transitions that carry the design's correctness claims, no chunk-write owner, no deployment artefact bodies, and a test suite that passes while every blocker in `critic_report.md` remains unfixed.

Three of the ten critic blockers are *re-created* inside the plan rather than closed by it:

* **C-02** — `schedule_retry` (752) still has no statement, so nothing clears `lease_expires_at`; the claim predicate at 281–282 still refuses the row it produces.
* **C-01** — `models.py` (727–732) still has no fence column on `chunks`, and no plan step owns the chunk persist write; step 21 lists "persist" as a stage with no function behind it.
* **C-03** — the reconciler (922–929) still has no expired-`processing` selector, and `due_retries` (754) is declared but never called.

A fourth blocker is introduced by the plan itself: replay (868–870) *resets* `lease_epoch`, which restarts the fencing token that the entire design depends on. That is not a documentation omission; implemented literally, it lets a zombie worker write over a live attempt.

## Per-Section Readiness

Blocking gaps are counted per section; a cross-sectional blocker appears under each section it blocks, so the column does not sum to the blocker total.

| Section | Lines | Verdict | Blocking gaps |
| --- | --- | --- | --- |
| Application | 700–888 | not ready | 4 |
| Background processing | 890–937 | not ready | 4 |
| Observability | 939–969 | not ready | 1 |
| Packaging and deployment | 971–1031 | not ready | 2 |
| Tests | 1033–1134 | not ready | 1 |
| Verification Plan | 1136–1157 | not ready | 1 |

## Prioritized Findings (Blockers → Major → Nits)

### IR-01 — Retry, fail, and replay transitions have no SQL, and none clears the lease — Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L745-757`; test at `L1053-1060`; claim predicate `L280-286`
* **Discrepancy Description**: Only `claim`, `finish`, and `expire_exhausted` have statements anywhere in the document (270–311). `fail`, `schedule_retry`, and `replay` are function names (751–753) with no columns, guards, or lease handling. `schedule_retry` takes `error_class` and `message` but no `attempts`, so the backoff `2^attempts × 10s` (388) cannot be computed inside it, and post-claim `attempts` (273) makes the first delay 10 s or 20 s depending on the reader. Nothing sets `lease_expires_at = NULL`, so a 20 s backoff yields a row that no claim can take for 15 minutes (281–282). A failure on the final permitted attempt writes `retrying` on a row no claim can take (278–279) instead of `failed`/`exhausted`.
* **Rationale & Recommendation**: This is critic blocker C-02, unfixed and relocated into an unnamed function. Add verbatim SQL for `fail`, `schedule_retry`, and `replay`, each epoch-guarded, with `lease_expires_at = NULL` on every non-`processing` transition; define `delay = 10 * 2 ** (attempts - 1)` on post-claim `attempts`; and make `schedule_retry` write `failed`/`exhausted` when `attempts >= max_attempts`.

### IR-02 — Replay resets the fencing token and leaves terminal fields stale — Severity: Blocker
* **Reviewer Lens:** `egm-style`, `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L865-872`; contradicted by `L145`, `L148-149`, `L228-230`
* **Discrepancy Description**: The route "resets `status`, `attempts`, `lease_epoch`, and `next_retry_at`" (869–870). CUJ 6 says `lease_epoch` is *incremented* (145). Restarting the epoch at 0 lets a worker from the prior epoch pass the `lease_epoch = $2` guard (300). No target value is given for any of the four columns. `lease_expires_at`, `finished_at`, `last_error`, `error_class`, `chunk_count`, `stage`, `progress`, and `dispatched_at` are untouched, so a replayed job is unclaimable until its old lease expires, reports the failed attempt's error and `chunk_count` (740–741), and suppresses reconciler republish for up to 120 s. The 409 is a read-then-write, so two concurrent replays both pass.
* **Rationale & Recommendation**: Enumerate one atomic statement: `UPDATE jobs SET status='queued', attempts=0, lease_epoch = lease_epoch + 1, lease_expires_at=NULL, next_retry_at=NULL, dispatched_at=NULL, finished_at=NULL, last_error=NULL, error_class=NULL, chunk_count=NULL, stage=NULL, progress=0 WHERE id=$1 AND status='failed'`, with rowcount 0 → 409; give the 202 body schema.

### IR-03 — The chunk persist write has no owner and no fence — Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L727-732`, `L908-920`; design at `L245-246`, `L367-369`
* **Discrepancy Description**: `models.py` maps "`Document`, `Job`, `Chunk` to the schema in the Technical Plan", so `chunks` keeps no `job_id` and no `lease_epoch`. Step 21 lists `persist` as a pipeline stage but no file, function, or statement owns the delete-then-insert/upsert. `job_state.finish` (750–751) takes only `chunk_count`. The design's own step 7 (367–369) specifies the transaction that is now unimplemented. Critic blockers C-01 (unfenced chunk writes) and C-28 (delete-then-insert vs `ON CONFLICT DO UPDATE`) survive into the plan without a decision.
* **Rationale & Recommendation**: Without a fence column no worker code can epoch-guard the chunk write, and the 1107–1117 test cannot fail on the corruption it claims to cover. Add the fence column and its guard to the model and migration, add `app/services/persist.py` (or a `persist(session, job_id, epoch, chunks)` in `job_state.py`), and pick one idempotence mechanism in the plan text.

### IR-04 — The reconciler has no expired-`processing` reclaim step — Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L922-929`; selectors at `L303-311`, `L325-327`
* **Discrepancy Description**: The beat task calls `dispatch_pending`, `publish_due_retries`, and `expire_exhausted`. None selects `status='processing'` with an expired lease while `attempts < max_attempts`: dispatch is restricted to `queued`/`retrying`, and `expire_exhausted` requires `attempts >= max_attempts`. `due_retries` is declared at 754 and never invoked. A worker killed at the 10-minute hard limit leaves a row no selector reaches.
* **Rationale & Recommendation**: Critic blocker C-03, unfixed. Add an explicit reclaim step with its SQL before dispatch (`status IN ('processing','queued','retrying') AND lease_expires_at < now() AND attempts < max_attempts`), and delete or wire `due_retries`.

### IR-05 — Deployment artefacts are prose, and the reconciler has no deployed identity — Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`, `egm-style`
* **Affected Scope:** `L973-992`, `L925-929`, `L977-978`
* **Discrepancy Description**: The Dockerfile entry names no base image, stage list, Python version, numeric UID, entrypoint, or `HEALTHCHECK`. The compose entry names eight services with no ports, volumes (except a RabbitMQ data volume), env values, replica counts, resource limits, or `depends_on: condition:` syntax; "health checks throughout" (988) does not say which services have one. Compose lists `beat` and no `reconciler`, while 978 says the image is "used by API, worker, and reconciler" and 992 claims compose "adds the reconciler process". `pg_try_advisory_lock(hash)` (928) leaves `hash` unbound, `Python hash()` is per-process salted, and the lock is session-scoped against a pooled async engine. No `beat_schedule` entry, task name, or `celerybeat-schedule` volume exists, and one RabbitMQ node cannot form a quorum.
* **Rationale & Recommendation**: `docker compose up` (1148) and the CI image build (1130–1133) cannot be produced from this text. Write the full Dockerfile and compose bodies; pick one deployment shape (single `beat` running the reconcile task, or a dedicated `reconciler` service) and delete the other from 159/690–692/978/992; give the lock a fixed key constant; state replica counts and the beat schedule volume.

### IR-06 — No plan step ever applies the migration — Severity: Blocker
* **Reviewer Lens:** `egm-codebase-details`
* **Affected Scope:** `L1017-1022`; `L1128-1134`; `L1148`
* **Discrepancy Description**: `0001_initial.py` creates the schema, but compose has no migrate service or entrypoint step, CI has no `alembic upgrade head`, the Verification Plan never runs it, and README lists only "local startup" (1027–1029). Every integration and E2E step runs against an empty database.
* **Rationale & Recommendation**: Add the upgrade to the API entrypoint or a one-shot compose service, to CI before integration, and to the README/verification list.

### IR-07 — Worker and beat metrics are never scraped, so every drill asserts an unobservable value — Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L958-969`, `L994-998`; drills at `L1150-1152`; design at `L452-456`
* **Discrepancy Description**: Metrics are defined in an `app` module, but `prometheus.yml` scrapes only `api:8000/metrics` (997). `prometheus_client`'s default registry is per-process: worker-side `documents_processed_total`, `stale_write_rejected_total`, `duplicate_delivery_total`, `retry_scheduled_total`, and both duration histograms exist only in worker memory. No `PROMETHEUS_MULTIPROC_DIR`, no worker exporter port, no Pushgateway is specified. `rerank_timeout_total` increments in the API process (808), so `rerank.py` has no named metric object.
* **Rationale & Recommendation**: Critic major C-11 persists, and it now invalidates the verification plan. Choose one transport (multiprocess mode with a shared directory, or a `start_http_server` side port per worker with a matching scrape target), wire it into the Dockerfile and compose, and name the metric objects each module imports.

### IR-08 — Celery configuration omits queue binding, routing, beat schedule, and batch limits — Severity: Blocker
* **Reviewer Lens:** `egm-style`, `egm-implementation-readiness`
* **Affected Scope:** `L892-906`, `L922-928`
* **Discrepancy Description**: "explicit queues `ingestion` and `reconcile` declared with `x-queue-type: quorum`" (899–900) is not an executable instruction: Celery declares queues through `task_queues` with `kombu.Queue` objects and `queue_arguments`. No `task_default_queue`, `task_routes`, or routing key is given, so `publish()` (783) routes to Celery's default `celery` queue — unquorum, undeclared, unconsumed. No `beat_schedule` entry, task path, `schedule` value, or `expires` is given, so the reconciler never fires. No `limit` value is stated for `dispatch_pending`, `publish_due_retries`, or `expire_exhausted`, though all three take one.
* **Rationale & Recommendation**: Provide the literal configuration block (`task_queues`, `task_default_queue`, `task_routes`, `beat_schedule`), and add a `*_BATCH_LIMIT` setting per selector, referenced at the call site.

### IR-09 — No exception-to-`error_class` classifier exists, and retry-write failure is unspecified — Severity: Blocker
* **Reviewer Lens:** `egm-style`, `egm-implementation-readiness`
* **Affected Scope:** `L771-778`, `L803-810`, `L908-920`; taxonomy at `L386-392`
* **Discrepancy Description**: `StorageUnavailable` is named as a typed exception (777) but nothing maps any exception to `transient`/`permanent`. Step 21 says it "catches ... classified exceptions to call `schedule_retry` or `fail`" (915) without naming a classifier. The per-class budgets ("retry once on the heavy queue", "higher-memory route") have no counter or queue behind them. It is unstated what the worker does when `schedule_retry` itself raises — with `acks_late` and Celery's default `task_acks_on_failure_or_timeout=True`, a re-raise acknowledges the message and loses the job. Also unstated: which metric object is incremented (913, 918) and whether `stage`/`progress` are written to the database.
* **Rationale & Recommendation**: Add `app/services/errors.py` with `classify(exc) -> Literal['transient','permanent','exhausted']` and an explicit mapping table; state that a failed retry write must not ack; name the metric objects and the progress-write calls.

### IR-10 — The test suite certifies the design with C-01 and C-02 still broken — Severity: Blocker
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L1053-1060`, `L1107-1117`
* **Discrepancy Description**: `test_job_state_retry.py` asserts status, `next_retry_at`, and republish timing; it never asserts `lease_expires_at IS NULL` after `schedule_retry`, so the C-02 implementation passes green (the republish assertion is satisfied by a worker that then claims nothing). `test_worker_crash.py` asserts "the stale worker's write is rejected" and "one chunk set"; neither distinguishes a rejected *status* write from a rejected *chunk* write, and `UNIQUE (document_id, chunk_index)` alone satisfies "one chunk set" while a zombie overwrites the contents. No kill point is named.
* **Rationale & Recommendation**: Add "after transient failure, `lease_expires_at IS NULL` and `claim()` succeeds once `next_retry_at` passes" and "the stale attempt's chunk write returns 0 rows and `chunks.content` is byte-identical to the winning attempt", with the injected kill point (after `embed`, before `persist`) named.

### IR-11 — Dependencies are unpinned and the test/build surface is missing — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L702-711`; verification at `L1138`
* **Discrepancy Description**: Names only, no version constraints, no `requires-python`, no build backend or package declaration for `app`, and no `pytest`, `pytest-asyncio`/`anyio`, `pytest-cov`, or `testcontainers` in a dev group — yet 1038 requires containers and 1140 runs pytest. `uv sync` is the stated build command but no `uv.lock` is created and no `[tool.uv]` is configured. "Tool settings for `ruff`, `mypy`, and `pytest`" (708) is the only statement about three files' worth of configuration.
* **Rationale & Recommendation**: Add a pinned dependency table, `requires-python`, a `[dependency-groups]` dev section, the pytest marker registration, and a `uv.lock` creation step; state the ruff/mypy/coverage config bodies.

### IR-12 — No environment-variable table; two settings are orphaned and six credentials are missing — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L713-721`, `L1000-1008`
* **Discrepancy Description**: Variables are listed with no type, default, or required flag. `DISPATCH_STALE_SECONDS` (720) is referenced by no selector. `PUBLISH_CONFIRM_TIMEOUT_MS` (719) is passed by neither `publish` caller (783, 787). Missing entirely: S3 credentials and region, `RABBITMQ_MANAGEMENT_URL`/user/password (required by 967), `MAX_UPLOAD_BYTES` (the 100 MB limit has no source), `LOG_LEVEL`, the OTLP endpoint, `RERANK_URL`, and `EMBEDDING_DIM`.
* **Rationale & Recommendation**: Add one table (name, type, default, required, consumer) and show each setting at its call site; delete the orphaned keys or wire them.

### IR-13 — `models.py` omits `audit_log` and every column-level detail the migration needs — Severity: Major
* **Reviewer Lens:** `egm-codebase-details`, `egm-implementation-readiness`
* **Affected Scope:** `L727-732`; schema at `L199-259`
* **Discrepancy Description**: Only three models are listed, so `audit_log` (required by 825–826 and 1021) has no model. No column types, nullability, or server defaults are given (`max_attempts=3`, `lease_epoch=0`). No CHECK for `error_class` (`transient|permanent|exhausted`, 227) and none for `progress` (0–100, 228). `tsv` is described only as indexed, not as a generated column, so the migration will use a one-argument `to_tsvector`, which is not `IMMUTABLE` and is rejected for a generated column. `VECTOR(1536)` is fixed (241, 731) while `EMBEDDING_MODEL` is configurable with no dimension (721).
* **Rationale & Recommendation**: Enumerate every model and column with type/default/constraint; add `AuditLog`; specify `tsv` as `Computed("to_tsvector('english', content)", persisted=True)`; add `EMBEDDING_DIM` and drive the column from it.

### IR-14 — Request/response schemas are incomplete and `top_k` is unconsumed — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L736-743`, `L839-847`, `L857-863`
* **Discrepancy Description**: `error` has no shape and no error envelope exists, although `main.py` maps "validation errors to the documented error codes" (886) that are documented nowhere. No replay request body (`reason`) or response schema. `status_url` format is undefined. `stage` is absent from `JobStatusResponse` although CUJ 1 requires it (94–95). `QueryRequest.top_k=3` is never consumed because `fuse` hardcodes `limit=10` (797) and no slice to `top_k` or top 3 is specified.
* **Rationale & Recommendation**: Type and default every field, add `ReplayRequest(reason: str)` and `ErrorResponse(code, message, correlation_id)`, fix `status_url` as an absolute URL, add `stage`, and define `top_k` as the final source count with bounds `1..10`.

### IR-15 — Upload ordering, conflict path, spool cleanup, and duplicate response are undefined — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-style`
* **Affected Scope:** `L759-769`, `L839-847`
* **Discrepancy Description**: The route says "uploads to S3; inserts document and job in one transaction" without stating which happens first; because `original_key` needs a `document_id`, the id must exist before the put, so the losing upload of a duplicate leaves an unreferenced object with no cleanup (critic C-13). `create_or_get_document`'s insert-then-read can read zero rows under READ COMMITTED, and no retry loop is stated. "Returns `created=False` for a duplicate with an existing terminal or active job" gives no HTTP status or body for that case. "Validates content type and size before buffering beyond the limit" (842–843) cannot be executed as written — size is known only after reading. `stream_to_spool(upload, max_bytes)` duplicates the limit check with no exception contract. No spool cleanup in `finally`.
* **Rationale & Recommendation**: State the exact sequence (spool→hash→insert/conflict-retry→put_original→commit→publish), the duplicate response code and body, the over-limit exception and its 400 code, and spool deletion in `finally`.

### IR-16 — Retrieval constants and the keyword mechanism are unspecified — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L793-801`; design at `L134-135`, `L422-433`
* **Discrepancy Description**: `bm25(..., k)` and `vector(..., k)` never fix `k` although the design says 50. `fuse(rankings, k=60, limit=10)` does not say whether ranks are 0- or 1-based, whether the branches are equally weighted, or what `rankings`' element type is, so the 1086 test has no ground truth. No step slices the fused list to 3 for the model. `bm25` over `tsv` remains unimplementable (critic C-09): no scorer, no extension, no weights are named.
* **Rationale & Recommendation**: State `k=50`, `score = Σ 1/(60 + rank)` with 1-based ranks, the explicit top-3 slice, and name the keyword scorer (`ts_rank_cd` with stated weights, or an extension with a score column).

### IR-17 — Outbox dispatch has no SQL, no ordering, no batch limit, and no commit granularity — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L780-792`
* **Discrepancy Description**: `dispatch_pending` and `publish_due_retries` specify no SELECT predicate, ordering, or `limit` value. `dispatch_pending` selects on stale `dispatched_at` (786; predicate 325–327) but has no `next_retry_at` filter, so a job that failed seconds ago republishes on the next 2 s pass and defeats backoff (critic C-17). `publish_due_retries` records no `dispatched_at`, so retry messages republish every interval. Whether the marker commits per row or per batch is unstated, which decides how many duplicates a crash produces. `publish(job_id, confirm_timeout_ms)` (783) cannot write the `correlation_id` header the design requires (447) because it is not a parameter.
* **Rationale & Recommendation**: Give both functions exact SQL (predicate, `ORDER BY`, `LIMIT`), one transaction per row, and add `correlation_id` to the signature.

### IR-18 — The 250 ms confirm and mandatory-return behaviour have no stated mechanism — Severity: Major
* **Reviewer Lens:** `egm-codebase-details`
* **Affected Scope:** `L783-788`, `L900-901`; design at `L320-337`
* **Discrepancy Description**: `publish` "returns `Published`/`Rejected` rather than raising" and uses "a return handler for unroutable messages", but the only mechanism given is `broker_transport_options={"confirm_publish": true}`, which blocks synchronously with no timeout; Celery's `apply_async` exposes neither a confirm timeout nor `on_return`. `Published`/`Rejected` are undefined types. The fast path never records `dispatched_at`, so the reconciler republishes every pass (and the 1078 test cannot pass).
* **Rationale & Recommendation**: State that `publish` drops to `kombu.Producer(mandatory=True, on_return=...)` on a confirm-select channel with a bounded wait, define the enum, and have the API route set `dispatched_at` on `Published`.

### IR-19 — The error taxonomy requires queues the plan never declares — Severity: Major
* **Reviewer Lens:** `egm-codebase-details`, `egm-implementation-readiness`
* **Affected Scope:** `L899-900`; contradicted by `L390-391`
* **Discrepancy Description**: Celery declares `ingestion` and `reconcile`. The error table requires a "heavy queue" (390) and a "higher-memory queue route" (391), both unimplementable, and `MemoryError` routing has no queue to route to. No `task_routes` exists to express either.
* **Rationale & Recommendation**: Declare all queues with `x-queue-type: quorum` and the routes that select them, or delete the two escalation paths from 390–391 and the corresponding test expectations.

### IR-20 — Metric semantics drift from the design, and no alert rule exists — Severity: Major
* **Reviewer Lens:** `egm-codebase-details`, `egm-style`, `egm-implementation-readiness`
* **Affected Scope:** `L958-969`, `L994-998`; design at `L452-459`, `L625-627`
* **Discrepancy Description**: `chunk_count` is listed as a metric at 453 and omitted at 961–965. "A background updater for the two gauges" (966) does not name which two of `queue_depth`, `dlq_size`, `reconcile_lag_seconds` are gauges, nor its host process, interval, or failure behaviour. `dlq_size` is fed from the RabbitMQ management API (967) although the design defines it as `count(*) WHERE status='failed'` (458). No histogram buckets, no `queue` label, no `reconcile_lag_seconds` formula or threshold. `prometheus.yml` (997) contains no alerting rules, though 625–627 says an alert is "required, not optional".
* **Rationale & Recommendation**: One table of metric → type → labels → owner → source; source `dlq_size` from SQL; add the alert rule file with the stated threshold.

### IR-21 — Observability wiring is named but not implementable — Severity: Major
* **Reviewer Lens:** `egm-style`, `egm-implementation-readiness`
* **Affected Scope:** `L941-947`, `L949-956`
* **Discrepancy Description**: A structlog processor "merging `correlation_id`, `job_id`, and `stage`" (944–946) cannot merge keys that were never bound; no middleware is specified as the binder, and the redaction target is unstated because headers are not logged by default. `configure_tracing()` names "an OTLP exporter" with no endpoint, service name, resource attributes, or sampler (952–953). "Celery instrumentation using task headers for context propagation" (955) names no library, no header, and no extraction point, and the OpenTelemetry Celery package is not in the dependency list.
* **Rationale & Recommendation**: Specify the contextvar binding order, the OTLP env vars and service name, and `CeleryInstrumentor` with W3C `traceparent`; add the package to the dependency list.

### IR-22 — `stage`/`progress` have no writer, and the public five states are never enumerated — Severity: Major
* **Reviewer Lens:** `egm-codebase-details`, `egm-implementation-readiness`
* **Affected Scope:** `L849-855`, `L908-920`; design at `L94-95`, `L217-218`
* **Discrepancy Description**: CUJ 1 promises a visible `stage` and `progress`, but `process_document` only sets "a span per stage" (914) and never writes either column, and `stage` is absent from `JobStatusResponse`. "Maps internal states to the public five" (853) cannot be executed: the five values are never listed anywhere in 1–693, only implied by SQL at 281/306/308.
* **Rationale & Recommendation**: Add `set_progress(session, job_id, epoch, stage, progress)` with named call sites, add `stage` to the response, and enumerate `queued|processing|retrying|done|failed` with the mapping (identity or otherwise).

### IR-23 — Reconciler indexes serve one of three selectors — Severity: Major
* **Reviewer Lens:** `egm-codebase-details`
* **Affected Scope:** `L730-731`; selectors at `L303-311`, `L325-327`
* **Discrepancy Description**: The only jobs index is `(status, next_retry_at)`, but the guarantee path filters `dispatched_at` and the exhaustion path filters `attempts`/`lease_expires_at`. Two sequential scans run every 2 s on the table that grows with every upload.
* **Rationale & Recommendation**: Add partial indexes on `(status, dispatched_at)` and `(lease_expires_at)` (or `(attempts)`), or collapse the selectors onto one indexable predicate.

### IR-24 — The plan has no phases or buildable checkpoints — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L694-699`
* **Discrepancy Description**: The standard requires phases that each leave the repository buildable and testable. The plan is a flat 44-item creation list with no ordering, no vertical slice, and no checkpoint naming the file subset and verification command per phase.
* **Rationale & Recommendation**: Split into phases (schema+state machine+tests → API/upload → worker/dispatch → reconciler → observability → deploy) with the exact files and command per phase.

### IR-25 — The unit-test lane requires containers, and the iteration counts disagree — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L1035-1042`, `L1044-1051`, `L1138-1147`
* **Discrepancy Description**: `conftest.py` starts ephemeral Postgres and RabbitMQ for the whole suite, and `test_job_state_claim.py` is deliberately DB-backed (1041–1042), yet the unit gate is `pytest tests/ -m "not integration"` (1140). The claim test would have to be marked `integration` or moved, and neither is stated; the `integration` marker is never registered. The test states "fifty concurrent claims" (1047) while verification requires "at least 20 iterations" (1140–1142), with no barrier or session-per-task mechanism.
* **Rationale & Recommendation**: Move container fixtures to `tests/integration/conftest.py`, mark DB tests, register `markers = ["integration"]`, and state "50 tasks behind one barrier, repeated 20×, exactly one non-None `Claim`".

### IR-26 — Test doubles, clock, and database isolation are undefined — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L1035-1042`
* **Discrepancy Description**: "fake parser, embedding, and S3 doubles" names no protocols, so the substitution point is undefined. "A clock helper" cannot expire a lease because every lease predicate uses server `now()`. No broker/publisher double exists for the unroutable-return case (1076–1077). No fixture names, DB isolation strategy, or teardown are given.
* **Rationale & Recommendation**: Name each fixture and its protocol (`Parser.parse`, `Embedder.embed`, the four storage functions), provide `expire_lease(job_id)` as an `UPDATE ... now() - interval '1 second'`, and a `FakePublisher` with scripted `Published`/`Rejected`/raise outcomes.

### IR-27 — Retrieval tests never exercise the keyword scorer — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L1083-1089`
* **Discrepancy Description**: The tests cover "RRF ordering on synthetic rankings" and filtering, but never run the keyword branch against a real `tsv` column and never assert a score or order. A `ts_rank_cd` placeholder passes every test, so critic C-09 remains uncertified.
* **Rationale & Recommendation**: Add a DB-backed test with two fixture chunks asserting the concrete score and order from the chosen scorer, plus the numeric RRF score for a fixed ranking pair.

### IR-28 — The end-to-end step has no artefact, command, or stopping condition — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L1148-1149`
* **Discrepancy Description**: "upload a 50-page sample" gives no path, no `curl` invocation, no token, no poll timeout or backoff, and no expected code. "check that each returned source id exists in `chunks`" gives no SQL. A fresh operator has nothing to upload and no termination condition.
* **Rationale & Recommendation**: Commit a fixture (`tests/fixtures/sample-50pp.pdf` or a generator), the exact request, "poll every 2 s for ≤180 s until `status=done`", and the verification SQL.

### IR-29 — The drills assert counters that are not exposed and a fault proxy that does not exist — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L1150-1157`
* **Discrepancy Description**: "confirm `duplicate_delivery_total` increments", "confirm `stale_write_rejected_total` increments", and "confirm `retrying` is observable" name no endpoint, query, or timeout; the counters are worker-side and therefore unscraped (IR-07). "point storage at a proxy that returns 503 for two attempts" specifies no proxy, image, or config. "retrying is observable" is unfalsifiable as written.
* **Rationale & Recommendation**: Name the metric endpoint that carries worker counters, add a `toxiproxy`/`fault-s3` service with its config, and give the exact SQL or metric query plus timeout per drill.

### IR-30 — The coverage gate and CI service containers are unwired — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`, `egm-codebase-details`
* **Affected Scope:** `L1128-1134`, `L1144`
* **Discrepancy Description**: "a coverage floor of 80% on `app/services`" has no `pytest-cov` dependency, no `--cov` flag in the unit command (1140), and no `[tool.coverage]` section; per-directory `fail_under` is not a pytest-cov option, so the gate needs `coverage report --include='app/services/*' --fail-under=80`. The integration job's Postgres/RabbitMQ service definitions are unstated.
* **Rationale & Recommendation**: Add the plugin, the coverage config, the exact report command, and the service container definitions.

### IR-31 — Alembic and migration contents are under-specified — Severity: Major
* **Reviewer Lens:** `egm-implementation-readiness`
* **Affected Scope:** `L1010-1022`
* **Discrepancy Description**: "configured against the async engine" omits the `run_sync` boilerplate, `script.py.mako`, a constraint naming convention, `down_revision`, and a downgrade policy. Migration 0001 duplicates the models' index definitions with no shared naming, so autogenerate will churn. Index build mode is unstated: `CREATE INDEX CONCURRENTLY` cannot run inside Alembic's default transaction.
* **Rationale & Recommendation**: Provide the `env.py` responsibilities line by line, the naming convention, `down_revision=None` with a stated no-downgrade policy, and the full 0001 DDL sharing constraint names with the models.

### IR-32 — The plan mutates the row the design calls a single attempt — Severity: Major
* **Reviewer Lens:** `egm-codebase-details`
* **Affected Scope:** `L868-870`; contradicted by `L195-197`, `L41`
* **Discrepancy Description**: The design says "one job is one attempt" and that each attempt has its own status, error, lease, and timing. Replay UPDATEs the existing row and resets its counters, and the non-FK `job_id` on `audit_log` is justified as "the record outlives the job row" (255), which never happens. Per-attempt history is still collapsed onto one row, so the design's stated advantage over Alternative B is only partly delivered.
* **Rationale & Recommendation**: State plainly that one job row accumulates attempts and delete "one row per attempt", or have replay insert a new job row and preserve the old one.

### IR-33 — Four of six pipeline stages have no duration metric — Severity: Major
* **Reviewer Lens:** `egm-style`, `egm-implementation-readiness`
* **Affected Scope:** `L914-915`, `L961-965`
* **Discrepancy Description**: The pipeline runs download, parse, chunk, embed, upload, persist, but only `parse_duration_seconds` and `embed_duration_seconds` exist. "With a span per stage" does not say whether a span wraps a verb or a function, so the trace and metric boundaries disagree.
* **Rationale & Recommendation**: Add `stage_duration_seconds{stage}` covering all six verbs and state that `stage(name)` wraps the same six names.

### IR-34 — Rationale fields state objectives or slogans, not constraints — Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** `L711`, `L722-723`
* **Discrepancy Description**: "one pinned dependency surface; no drifting requirements file" is a verbless fragment, and "the timing budget must be readable in one place" is an objective, not a justification for this file.
* **Rationale & Recommendation**: Rewrite as "one dependency list, pinned in `pyproject.toml`; the timing budget is declared once in `config.py` and read by every task decorator."

### IR-35 — Unenforced absolutes in module scope — Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** `L747-748`
* **Discrepancy Description**: "This is the critical module" is an evaluation, and "the only code allowed to write `jobs.status`" has no enforcement mechanism.
* **Rationale & Recommendation**: State the constraint as a rule with a CI check (`rg 'UPDATE jobs' app --glob '!app/services/job_state.py'` fails on a match).

### IR-36 — Parameter name drifts from column name, and the guard is described as jargon — Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** `L749-755`
* **Discrepancy Description**: The column is `lease_epoch`; the parameter is `epoch`; the mapping is never stated. "Returns `False` when the guard matches no row" names no predicate.
* **Rationale & Recommendation**: "Every writer takes `epoch`, the caller's `jobs.lease_epoch`, and returns `False` when `WHERE job_id = :job_id AND lease_epoch = :epoch` updates zero rows."

### IR-37 — Two phrases name no action — Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** `L845`, `L917-918`
* **Discrepancy Description**: "best-effort publishes after commit" does not say what the route returns if publish raises. "switches on the outcome of every epoch-guarded write" names no call, branch, or success behaviour.
* **Rationale & Recommendation**: "calls `publish` once; a `Rejected` result or broker error is logged as `publish_deferred` and the route still returns 202" and "inspects the boolean returned by `finish`/`fail`/`schedule_retry`; on `False` logs `stale_write_rejected` and returns".

### IR-38 — README omits the query its own rationale says operators need — Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** `L1027-1031`
* **Discrepancy Description**: The rationale says "operators need the query" and the Proposed Changes never list it, so the deliverable can satisfy the entry without containing it.
* **Rationale & Recommendation**: Put the failed-job query verbatim in the deliverable: `SELECT id, error_class, last_error, attempts FROM jobs WHERE status='failed' ORDER BY finished_at DESC LIMIT 50;`

### IR-39 — One word carries three meanings across modules, tasks, and queues — Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** `L759`, `L899`, `L911`
* **Discrepancy Description**: "ingestion" names a service module, a Celery task file, and a queue; a reader cannot tell whether `ingestion.py` is imported by the API or the worker.
* **Rationale & Recommendation**: Rename the queue `ingest` and the task module `process`, or state the mapping explicitly.

### IR-40 — Rationale paragraphs re-argue the architecture and will drift from lines 1–693 — Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** `L789-791`, `L930-931`, `L990-992`, `L1006-1008`
* **Discrepancy Description**: "publish-then-mark is the ordering that turns a crash into a duplicate (harmless)", "this is the mechanism that makes broker loss survivable", and "matches the SRS service list except for the broker" restate design decisions in a second place with different wording, including a redundant claim about Redis at 929.
* **Rationale & Recommendation**: Replace each with a one-line constraint and a cross-reference to the design section.

### IR-41 — Test rationale is an evaluation, not a coverage statement — Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** `L1051`, `L1089`
* **Discrepancy Description**: "these are the invariants the entire design rests on" and "cheap to pin down" are unverifiable and do not name what the file covers.
* **Rationale & Recommendation**: "covers one-winner claim, live-lease block, `max_attempts` block, stale-epoch zero-row update, expiry epoch increment."

## Test Adequacy Against Known Blockers

| Critic blocker | Plan test that should catch it | Does it? | Why not |
| --- | --- | --- | --- |
| C-01 unfenced chunk writes | `test_worker_crash.py` (1107–1117) | No | Asserts "one chunk set", satisfied by `UNIQUE (document_id, chunk_index)` while a zombie overwrites `content`; no fence column exists to assert on |
| C-02 lease not cleared on retry | `test_job_state_retry.py` (1053–1060) | No | Asserts status and `next_retry_at` only; never asserts `lease_expires_at IS NULL` or that `claim()` succeeds |
| C-03 expired-`processing` row | none | No | No test names a `processing` row whose lease expired and `attempts < max_attempts`; the reconcile path is asserted only for dispatch and exhaustion |
| C-09 BM25 claim | `test_retrieval.py` (1083–1089) | No | Synthetic rankings only; keyword branch never executed against `tsv` |
| C-28 chunk idempotence | `test_worker_crash.py` | No | "one chunk set" cannot distinguish delete-then-insert from upsert, and the plan specifies neither |
| C-11 worker metric transport | verification drills (1150–1152) | No | No scrape target carries worker counters |

## The Three Findings That Most Block Implementation

1. **IR-01** — `schedule_retry`/`fail`/`replay` have no SQL and none clears `lease_expires_at`, so the retry path cannot be written without re-creating critic blocker C-02.
2. **IR-03** — no plan step owns the chunk persist write and `chunks` has no fence column, so C-01 is unimplementable and the crash test cannot fail on corruption.
3. **IR-04** — the reconciler has no expired-`processing` selector, so a worker killed at the hard limit leaves a row no component reclaims (C-03).
