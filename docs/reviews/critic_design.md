# Design Critic Review — Asynchronous Document Processing and Retrieval Service

**Target:** `docs/designs/asynchronous-document-processing.md`, lines 1–693 (feature range; `## Detailed Implementation Plan` excluded)
**Standard:** `docs/reviews/standards/feature-spec-standard.md`
**Baseline:** `docs/srs.md`
**Method:** line-by-line audit; no code executed and no benchmarks run. Performance findings concern missing evidence and implausible budgets, not measured results.

**Verdict:** the document is well-structured and unusually candid about its trade-offs, but it fails the standard on the Alternatives Rule (the most viable alternative is missing, and two rejections are asserted rather than evidenced) and it fails its own reliability goals: the recovery model has two dead-ends, and the exactly-once claim is not actually enforced at the data layer. The retrieval NFR is stated as unachievable by the document itself and then left unresolved.

Counts: 🔴 6 · 🟡 20 · 🟢 10

## 🔴 Blockers

### B1 — Chunk writes are not fenced; a stale worker can overwrite a completed document's chunks
**Scope:** lines 232–246 (chunks schema), 295–301 (terminal guard), 367–369 (step 7), 62–64 (goals).

The epoch guard is applied only to the `jobs` terminal update. The chunk rewrite is `DELETE FROM chunks WHERE document_id=$1` followed by inserts — the delete is keyed on `document_id` and carries no `job_id` or `lease_epoch`, and `chunks` has no column to carry one (lines 232–243). A worker whose lease expired can therefore delete and replace the chunk set of a document that a newer attempt already completed. If the epoch guard then matches zero rows, nothing says the transaction is aborted; as written, step 7 commits the chunk delete/insert and only the status update fails. That directly contradicts goals at lines 62–64 ("a stale worker cannot overwrite a newer attempt's result", "no duplicate chunks … when re-run").

**What breaks:** document corruption and wrong retrieval results after any lease overlap; the failure is silent because the job still reads `done` from the winning attempt.
**What the document should say instead:** `chunks` carries `job_id` and `lease_epoch`; the rewrite runs as one statement conditioned on `EXISTS (SELECT 1 FROM jobs WHERE id=$1 AND lease_epoch=$2 AND status='processing')`, or the job row is locked `FOR UPDATE` for the duration and the transaction aborts on epoch mismatch. No `DELETE` may be keyed on `document_id` alone.

### B2 — Transient retries are republished into a claim that cannot match, so CUJ 3 is false
**Scope:** lines 270–286 (claim), 386–396 (retry table), 111–118 (CUJ 3).

The claim requires, for `retrying`, that `lease_expires_at IS NULL OR lease_expires_at < now()` (lines 280–284). The worker's retry action sets `status='retrying'` and `next_retry_at` and acks (line 388) but never clears `lease_expires_at`, which was set to `now() + 15 minutes` at claim time (line 275). Backoff is 20/40/80 s (line 388; divergence row 4, line 676). The reconciler republishes at ~20 s; the message is consumed; the claim matches nothing; the worker acks — exactly the "normal duplicate" pattern described at lines 345–349. The job does not become claimable until T+15 min.

**What breaks:** CUJ 3 ("reaches `done` … after the backoff", lines 116–118) and the stated recovery bound (lines 59–61) are both wrong; every transient S3 blip costs a 15-minute stall.
**What the document should say instead:** the retry write must set `lease_expires_at = NULL` (or `now()`), and the reconciler's republish selector must require `next_retry_at <= now()`.

### B3 — A hard-limit kill leaves a `processing` row with no republish path
**Scope:** lines 303–311 (fail query), 325–327 (dispatch selector), 398–414 (timing budget), 159–160 ("expires stale leases").

Hard limit 10 min < lease 15 min (lines 403–406). A worker killed at the hard limit has its message requeued, the duplicate is rejected by the live lease and acked, and then nothing happens: the dispatch selector covers only `queued`/`retrying` (lines 325–327), and the fail query covers only `attempts >= max_attempts` (lines 305–311). The component description at line 160 says the reconciler "expires stale leases", but there is no statement, transition, or publish defined for it. With no message in flight, the row stalls indefinitely.

**What breaks:** every hard-limit/OOM/container-kill event produces a permanently stuck job; this is the most common real-world failure, not the lease-expiry case CUJ 2 describes.
**What the document should say instead:** a defined reconciler step selects `processing AND lease_expires_at < now() AND attempts < max_attempts`, transitions it to `queued` (guarded on the observed `lease_epoch`) and publishes; and the epoch guard on all writes makes the zombie-worker race safe.

### B4 — The 200 ms P95 hybrid-retrieval target is presented as unmet and left unresolved
**Scope:** lines 66–67, 420–443, 490–493, 606–609.

The budget chain includes: query embedding (an unstated local-vs-API decision), GIN `ts_rank` ordering over all matching rows, HNSW search over ~1M×1536 vectors, fusion, top-10, and a cross-encoder. There is no per-stage budget, no hardware, no benchmark, no `ef_search`, no statement timeout. The document concedes the conflict ("200 ms P95 cannot contain a cross-encoder pass", line 606–607) and then records it as an open question (lines 490–493). A goal that contains an unresolved "either inside that budget or explicitly excluded" disjunction (lines 66–67) is not testable.

**What breaks:** NFR-PERF-03 cannot be accepted or rejected as written; the query endpoint's headline SLA is undefined.
**What the document should say instead:** scope the 200 ms to retrieval-only (query embed + both searches + RRF), which is the traceable reading of FR-RET-01 vs FR-RET-02, and exclude reranking explicitly; then publish a per-stage P95 budget table and a 1M-chunk benchmark on named hardware.

### B5 — The RabbitMQ decision does not deliver the recovery or durability benefit claimed
**Scope:** lines 17–21, 320–340, 472–476, 523–537, 631–632.

Three independent defects:
1. **Recovery is gated by the lease, not the broker.** Any fast redelivery is consumed and acked while the lease is live (lines 345–349). The job becomes claimable only at lease expiry, and the reconciler republishes then regardless of broker (lines 325–327). RabbitMQ therefore shortens only a no-op, not the correctness bound. The bound moved from the SRS's `visibility_timeout=3600` to 900 s because the *lease* changed, which is independent of the broker.
2. **"Replicated" is false on the implied deployment.** A quorum queue replicates to a majority; a single-node broker has no majority. The document says a "new stateful service" singular (line 631) and never specifies a 3-node cluster, disks, or failure domains, so the publisher-confirm claim at lines 322–323 degrades to a local fsync.
3. **The `mandatory` return path is custom Kombu work.** The fast path waits 250 ms on the request path (lines 320–324) against a 500 ms P99 (line 57), and a returned message is only detectable if the AMQP return callback is wired through Celery, which the design hand-waves (lines 333–337).

**What breaks:** the central architectural thesis ("a queue that usually works" vs "state survives a crash", line 21) is unsupported, while the operational surface grows from one Redis node to a clustered broker.
**What the document should say instead:** RabbitMQ is adopted for per-message acks and queue-level redelivery, **not** for a shorter recovery bound (which is the 900 s lease); it requires a 3-node cluster to justify the durability sentence, otherwise keep Redis with `visibility_timeout = 2 × lease` and accept identical recovery latency.

### B6 — The query endpoint ships with no tenant scope and an unmitigated prompt-injection surface
**Scope:** lines 77–80, 129–137, 439–443, 589–594.

Tenant scoping is deferred to a "blocking prerequisite" (lines 77–80, 591–594) while the endpoint is specified as shippable on a "trusted network". Every caller with the shared bearer token can read snippets from every document (line 591–592). Document text is inserted into the LLM context with no trust boundary; the only defence is validating that cited `chunk_id`s exist in the retrieved set (lines 439–440), which prevents fabricated IDs but not instruction injection inside a document, cross-chunk exfiltration, or deliberate answer poisoning of the shared corpus. With a single shared token there is also no separation between ordinary callers and the replay operator.

**What breaks:** one malicious document can influence every user's answers; one caller can read every tenant's content.
**What the document should say instead:** retrieved text is untrusted input — delimit it, instruct the model to ignore embedded instructions, validate citations against the exact top-3 set, and hold an injection evaluation; and do not expose `/v1/query` until a `tenant_id` filter is mandatory on both branches.

## 🟡 Major

### M1 — No capacity/load model anywhere
**Scope:** lines 66, 583–587.
There is no upload rate, query QPS, corpus growth rate, or concurrency figure — only "one million chunks". Every scalability statement ("adequate", "what one Postgres primary can serve", line 580–581) is therefore unfalsifiable, and no resource can be sized. The standard requires scalability limits to be identified; a single corpus-size number is not a limit. **Say instead:** peak uploads/day, peak query QPS, P95 document size distribution, corpus growth/month, and the derived DB/QPS/embedding-token ceilings.

### M2 — The single reconciler has no interval, no HA, no indexes, and an ambiguous implementation
**Scope:** lines 159–160, 325–327, 616–627, 633–634, 690–692.
"Leader-elected loop, or a Celery beat task" (line 159) is two different failure models left open; beat is a single scheduler with no failover, and the leader-election mechanism is named only incidentally (advisory lock, lines 475–476). No interval, batch size, statement timeout, or overlap protection is defined, and `jobs` (lines 211–230) lists no indexes at all for `(status, dispatched_at)`, `(status, next_retry_at)`, `(status, lease_expires_at)` — each pass is a sequential scan at scale. Publishing 1,000 backlogged jobs at 250 ms per confirm is >4 minutes per pass, which then overlaps the next pass. `reconcile_lag_seconds` is named (line 456) but never defined and has no threshold. An alert is detection, not mitigation, and the standard asks for mitigation. **Say instead:** a `reconcile` task on a fixed 5 s interval, stateless, run on ≥2 replicas, batched via `SKIP LOCKED`, with the three partial indexes, a defined lag SLO, and a manual runbook for "beat is down".

### M3 — Dispatch timing is self-contradictory and can consume the entire end-to-end SLO
**Scope:** lines 325–327, 394–396, 65, 118.
The selector as written selects `queued`/`retrying` with `dispatched_at` null or older than two minutes, and does not include `next_retry_at`; as written it ignores backoff entirely (the intent is stated at line 394 but not in the query). Separately, a single failed fast-path publish costs up to 2 minutes of queue latency — exactly the 120 s P95 end-to-end target (line 65) — before processing starts. Broker recovery after an outage republishes the whole backlog with no jitter or rate limit. **Say instead:** the exact predicate; a 2-minute marker justified against the P95 budget or reduced to seconds; jittered, rate-limited republish on recovery.

### M4 — Concurrent identical uploads have no defined conflict path
**Scope:** lines 120–127, 203–204.
`file_hash` is UNIQUE, and CUJ 4 explicitly says two connections may upload identical bytes concurrently. Both pass the "no match" check, one insert raises a unique violation, and nothing in the design says it is caught and re-selected with the existing `document_id`/`job_id` in the same transaction. **Say instead:** `INSERT … ON CONFLICT (file_hash) DO NOTHING RETURNING` plus a re-select-and-create-or-return-job step, with the 202 contract preserved for both requests.

### M5 — The retry policy contradicts its own attempt accounting
**Scope:** lines 219–220, 388–392, 343–344, 679.
`MemoryError` is retried "on a larger-memory route" (line 391), but a container OOM kill runs no Python code: `task_reject_on_worker_lost` simply requeues to the same queue, and `MemoryError` is not raised reliably under the OOM killer. Separately, "retry once on the heavy queue; second occurrence failed" (line 390) and "retry with a higher-memory route, then failed" (line 391) are orthogonal budgets not represented in `attempts`/`max_attempts` (lines 219–220); they can never trigger deterministically. Exhausted jobs also linger in `retrying` churn: `attempts=max_attempts` fails the claim, the republish is acked as a duplicate every interval until lease expiry (up to 15 min), inflating `duplicate_delivery_total`. **Say instead:** one budget; OOM handled by queue routing at dispatch, not by catching an exception; exhausted rows failed immediately, not after lease expiry.

### M6 — HNSW is deferred to defaults with no sizing or recall target
**Scope:** lines 241, 571–581, 641–642.
1M × 1536 float4 ≈ 6.1 GB before graph and per-element overhead (~7–9 GB with `m=16`), plus 2–3 GB of text/tsv. No `m`, `ef_construction`, `ef_search`, `maintenance_work_mem`, build-time, or RAM budget is given; line 641 says the migration "does not tune" the parameters. Default `ef_search=40` does not guarantee the recall implied by a 200 ms retrieval answer, and "adequate" (line 578) is asserted without a recall number. **Say instead:** index parameters, target recall@50, index bytes, and the instance RAM required to keep it resident; state the degradation when it is not resident.

### M7 — The `document_ids` filter is treated as a free `WHERE` clause
**Scope:** lines 441–443.
pgvector applies filters after (or iteratively around) the ANN scan; a selective filter can return fewer than 50 candidates or require a much larger `ef_search`, blowing the latency budget. Nothing specifies pgvector version, `hnsw.iterative_scan`, or `ef_search` adjustment for filtered queries, and the filter list is unbounded. **Say instead:** the version and iterative-scan setting, an `ef_search` floor under filtering, a cap on `document_ids` count, and a measured worst case for a one-document filter.

### M8 — Query embedding is outside the stated budget and outside the design
**Scope:** lines 423, 66–67.
The diagram starts with "embed query" inside the 200 ms box. No decision is made between a local model (10–50 ms, needs CPU/GPU and weights in the API) and a provider call (50–300 ms, external availability dependency). No timeout, fallback, or cache is defined. **Say instead:** which embedder serves queries, its P95, its failure mode, and whether the API or a retriever service owns it.

### M9 — The reranker conflict is manufactured and then used to avoid resolving it
**Scope:** lines 429–431, 490–493, 606–609.
FR-RET-01 (SRS line 177) sets the 200 ms target on retrieval; FR-RET-02 (SRS lines 181–183) gives reranking a separate 5 s timeout. A 5 s timeout inside a 200 ms budget is 25× the budget and can never usefully fire there. The document calls the SRS "ambiguous" (line 492) rather than reading the two requirements as scoped separately, then leaves NFR-PERF-03 unresolved. It also asserts ("cannot contain a cross-encoder on ten pairs on CPU") without a measurement — a distilled MiniLM cross-encoder on ten batched pairs is plausibly inside 200 ms on a modern CPU, so the assertion cuts both ways. **Say instead:** retrieval-only budget, reranking measured and reported separately, and a concrete model+hardware decision.

### M10 — Inline embedding has no quota model and violates NFR-SCAL-02
**Scope:** lines 365, 467–469, 657–658, 680; SRS line 285.
The justification ("a second claim protocol and a partial-result state", line 467) overstates the complexity — the message is only a job id, the `stage` column already exists, and a second task can use the same single epoch fence. It understates the cost: parse-worker slots are held across external embedding round-trips; any 429/timeout fails the whole attempt and re-runs parse+chunk on retry (cost and the 120 s P95); no provider rate limit, token budget, or batch concurrency is stated; and NFR-SCAL-02 ("at minimum two queues") is violated with no re-baseline beyond a divergence table row. The stated split trigger (embedding > ⅓ of job time) is a latency trigger, not the quota trigger that should govern. **Say instead:** inline only if provider P95 for 50 pages < 30 s and quota ≥ peak batch; otherwise persist chunks at `stage='embed'` and enqueue an `embedding` task keyed by `(job_id, lease_epoch)` with the same fence.

### M11 — No data lifecycle: retention, deletion, erasure, or backup
**Scope:** lines 193–263, 616–620.
Documents, chunks, vectors, S3 originals/results, and `audit_log` have no retention policy, no deletion API, and no erasure path. Storage grows linearly with the corpus (≈10 GB per million chunks) and a subject-access/erasure request cannot be satisfied. There is also no backup/RPO/RTO for Postgres or the object store, and no restore-ordering statement for the two stores; the acknowledged single-primary risk (lines 618–620) has no recovery plan. **Say instead:** retention per object class, a delete/erasure API that cascades to chunks and S3, backup cadence and RPO/RTO, and restore ordering.

### M12 — Parser attack surface is unbounded inside the 100 MB limit
**Scope:** lines 206–207, 362–363.
DOCX is a ZIP: 100 MB compressed can inflate to multiple GB, and a crafted archive can exhaust worker memory or disk before any time limit fires. PDF parser CVEs, pathological layouts, and embedded content are unaddressed. The parser runs with no stated sandbox, no subprocess resource limits, no decompression cap, and no network egress restriction. **Say instead:** run the parser in a subprocess/container with RSS, CPU, wall-clock, file-size, and decompressed-bytes limits; no egress; and a document validation step before parsing.

### M13 — Admin replay has no authorization, no rate limit, and leaves stale state
**Scope:** lines 139–147, 253–263, 455–459.
With one shared bearer token, every caller is an "operator" (line 256 says the operator is a "token label or caller identity" — undefined). Replay resets the retry budget, so a permanently failing document can be replayed indefinitely, each time paying parse+embedding cost: a cost-amplification and DoS vector. The replay write is not described as `WHERE status='failed'` (two concurrent replays), and it does not clear `finished_at`, `last_error`, `error_class`, `chunk_count`, `stage`, or `progress`, so a replayed `queued` job reports stale terminal fields. `audit_log` is not append-only and has no retention. **Say instead:** an operator role distinct from the caller role, a replay rate limit, a guarded conditional update, an explicit field-reset list, and an append-only audit table.

### M14 — SHA-256 and local staging of a 100 MB file sit inside the 500 ms P99
**Scope:** lines 57, 309–316; SRS line 102.
The SRS excludes only the S3 transfer, not hashing or local staging. Hashing 100 MB plus multipart parsing/writing to disk plus the DB commit plus an optional 250 ms broker confirm leaves little margin at the maximum size. No streaming design, no hashing location (API vs worker), and no measurement is given. **Say instead:** where hashing happens, that it streams, and a measured P99 at the 100 MB boundary; or move hashing off the response path and make FR-ING-02's idempotency check eventual.

### M15 — Security posture is documented non-compliance, not mitigation
**Scope:** lines 595–602, 685.
`/metrics` is unauthenticated by exception to NFR-SEC-01 with only "restrict at the network layer"; NFR-SEC-04 (SSE) is never mentioned; TLS to Postgres/RabbitMQ/S3, secret injection/rotation, and broker default-credential removal are absent. The design thereby hands deployment the enforcement of several SRS "shall" requirements without an acceptance test. **Say instead:** the specific compensating control (network policy, mTLS), the SSE setting on both buckets, and the secret source for every connection string.

### M16 — No traceability matrix; SRS requirements are silently dropped
**Scope:** lines 583–587, 666–693.
The divergence table records differences, not coverage. With no FR/NFR→section matrix, the following have no design treatment: NFR-REL-04 (Postgres down → 503 without file loss), NFR-SEC-04 (SSE), NFR-MAINT-03 (80% critical-path coverage), FR-ING-01 validation error codes, FR-OBS-04 log fields, and AC-08's "within 10 seconds" DLQ alert (the DLQ is redefined as a query, so AC-08 needs re-baselining, not silence). **Say instead:** a row-per-requirement table: requirement → design section → test.

### M17 — The Alternatives Rule is formally satisfied and substantively failed
**Scope:** lines 495–581.
The most viable alternative for a system that already has a `jobs` table and a polling reconciler — Postgres as the queue via `SELECT … FOR UPDATE SKIP LOCKED` — is absent. The document's own argument that "the reconciler still exists for dispatch" (lines 550–551) is used only to reject Alternative D; it argues just as strongly for deleting the broker and its dual publish path. Rejections C and D are asserted ("recovery latency would be tied to a timeout", line 533) when the accepted design is also tied to a lease timeout (see B5). The standard requires viable designs to be "considered and rejected for specific, documented reasons"; two of the six are assertions. **Say instead:** add the Postgres-queue alternative with a real comparison (no broker, no dual path, `SKIP LOCKED` concurrency, `pg_notify` latency), and restate the Redis rejection on measured numbers.

### M18 — Delete-then-upsert is contradictory and destabilizes `chunk_id`
**Scope:** lines 245–246, 367–369.
Deleting all chunks for the document makes `ON CONFLICT (document_id, chunk_index) DO UPDATE` unreachable except in a concurrent-writer race, which is exactly the case where it produces interleaved sets. The delete also means every retry assigns new `chunk.id` values, so any previously returned citation becomes a dangling reference. **Say instead:** upsert only, or delete-and-insert with an explicit statement that chunk IDs are ephemeral and citations must be re-resolved per query.

### M19 — Worker temp storage has no quota and leaks on every crash
**Scope:** lines 353–370.
The per-attempt directory is correct for collision avoidance, but step 8 (cleanup) is skipped on kill/OOM/disk-full, and each attempt holds a 100 MB original plus parser intermediates and result JSON. Ten workers over a day of crashes can fill the host. No tmpfs, disk quota, age-based sweeper, or admission check is defined. **Say instead:** a startup/periodic sweeper keyed on directory age, a documented disk-per-concurrency figure, and a pre-flight free-space check that fails the attempt as transient.

### M20 — `file_hash` UNIQUE permanently traps failed documents
**Scope:** lines 120–127, 203–204.
Because dedupe returns the existing job for a failed hash (line 127) and the unique constraint prevents a new document row, re-uploading a file that failed for a permanent reason (encrypted PDF, corrupt container) can never start clean work — only an admin replay, which will fail identically. This is a policy decision presented as an idempotency detail. **Say instead:** failed-hash re-upload creates a new job (or is explicitly rejected with a documented error) and a separate replay policy for permanent failures.

## 🟢 Nits

- **N1** (lines 153–163, 633–634): "Four runnable processes" then lists three (API, Worker, Reconciler); beat later makes five. Fix the count.
- **N2** (line 41): "replayed once" implies a bound that nothing enforces.
- **N3** (lines 613–614): "satisfies at any realistic volume" is an unbacked absolute.
- **N4** (line 452): `documents_processed_total` increments per terminal transition, so replayed jobs count as new documents. Rename or add a `job_id`-deduped counter.
- **N5** (lines 227–228): `error_class` and `progress` have no CHECK/range constraint despite a CHECK for `status`.
- **N6** (lines 241–242): `VECTOR(1536)` hardcodes the dimension while `embed_model` implies model changes; state the re-embedding schema consequence.
- **N7** (line 453): `queue_depth`'s source is unstated (RabbitMQ management API/plugin and its auth are an extra dependency).
- **N8** (lines 68–69): "one service class" for all transitions is contradicted by worker SQL, reconciler SQL, and the replay route.
- **N9** (lines 225, 447–448): `correlation_id` lives on `jobs` but not `documents`, and a duplicate upload's second request logs a different correlation id than the stored one (SRS line 326 requires it on `documents`).
- **N10** (lines 366–374): result artifacts are uploaded before the DB commit, so a permanently failed attempt leaves `results/{document_id}/` inconsistent with the chunk table; plus no 404/413/timeout semantics are specified for `GET /v1/jobs/{id}` or `POST /v1/query`.

## Counter-arguments to the document's four justifications (consolidated)

**1. "RabbitMQ instead of Redis, because redelivery is per message rather than on a global timer" (lines 17–21, 472–476, 523–537).**
The claim is true about broker mechanics and irrelevant to recovery. The claim predicate (lines 280–284) consumes and discards any delivery while the lease is live — the document says so itself at lines 345–349 — and the job becomes claimable only at lease expiry, when the reconciler publishes independently of the broker. RabbitMQ therefore optimizes the latency of a no-op. It does not move the correctness bound; the lease does. Meanwhile the durability sentence (lines 322–323) requires a 3-node quorum, which the specified single-service deployment (line 631) does not provide, and the `mandatory` return path requires custom Kombu plumbing not described. Net: a clustered stateful service, its upgrade/monitoring/disk burden, and a dual publish path, bought for a latency improvement that the lease gate erases. The honest version is: "RabbitMQ is chosen for per-message acks and queue-level redelivery; it does not shorten recovery, which is lease-bound. Adopt it only with a 3-node cluster; otherwise Redis with `visibility_timeout = 2 × lease` is equivalent here."

**2. "One reconciler loop is sufficient; an alert on `reconcile_lag_seconds` covers it" (lines 159–160, 616–627, 690–692).**
An alert is not a mitigation, and the standard asks for mitigation. This loop is the only component that recovers lost dispatches and (per B3) expired `processing` leases; it is single-instance by construction (beat has no HA), has no defined interval/batch/timeout, runs unindexed scans, and can overlap itself. Worse, the two states that most need it — a `retrying` row whose lease is still live, and a `processing` row killed at the hard limit — are not in its selectors. The design has concentrated 100% of recovery correctness in the least-specified component and replaced a mechanism with a dashboard. The fix is not rhetoric: stateless replicas, `SKIP LOCKED` batches, three partial indexes, a defined interval and lag SLO, and an explicit "beat is dead" runbook.

**3. "Embedding stays inline; splitting would add a second claim protocol and partial-result state" (lines 467–469).**
The message carries only a job id, the `stage` column already exists, and the epoch fence is already the single guard for every write — a second task keyed by `(job_id, lease_epoch)` adds a queue and a task, not a new claim protocol. What inline embedding actually adds is coupling: parser concurrency is held across an external provider's latency and quota, any 429 or timeout fails the whole attempt and re-runs parse+chunk (cost, and the 120 s P95), and NFR-SCAL-02's two-queue requirement is violated (divergence row 8) with no re-baseline. There is no token budget, no provider rate limit, no cache, and no partial-progress checkpoint. The trigger ("embedding > ⅓ of job time") measures latency, not the quota/cost ceiling that should decide the split.

**4. "Hybrid retrieval at 200 ms P95 over one million chunks" (lines 66–67, 420–443, 606–609).**
The document asserts the target, concedes the reranker conflict, and defers both to an open question. Missing from the budget: the query embedding call (potentially the largest single term), GIN `ts_rank` ordering over all matching rows (not BM25; PostgreSQL's `ts_rank` has no corpus IDF in the BM25 sense, so the "BM25" label overstates ranking quality), HNSW parameters and recall, and any hardware. At ~7–9 GB the index must be resident or P95 degrades by an order of magnitude, and no RAM figure is given. The filtered-query case (`document_ids`) makes ANN recall a function of the filter, not the index. The 5 s rerank timeout inside a 200 ms budget is incoherent, and the SRS does not actually require reranking inside that budget — FR-RET-01 scopes 200 ms to retrieval, FR-RET-02 gives reranking its own 5 s. The document manufactures an ambiguity it could resolve by reading its own baseline, then uses it to leave NFR-PERF-03 untestable.

## Standard and traceability compliance

| Standard clause | Status | Evidence |
|:---|:---|:---|
| Problem statement | Pass | lines 28–53 |
| Goals & non-goals | Partial | Goals contain an unresolved disjunction (66–67); non-goals omit retention/erasure |
| Proposed architecture | Pass | 149–493 |
| Alternatives considered | **Fail (substantive)** | Missing Postgres-`SKIP LOCKED` queue; C/D rejections asserted (523–556) |
| Risks & mitigations | **Fail** | Recovery is detection-only (616–627); no parser, retention, backup, or quota risks |
| Scalability limits identified | **Fail** | No load model (M1) |
| Cost/operations | **Fail** | No token, storage, QPS, or instance sizing (629–634) |
| Requirements traceability | **Fail** | No matrix; NFR-REL-04, NFR-SEC-04, NFR-MAINT-03, FR-ING-01, FR-OBS-04, AC-08 untreated |
