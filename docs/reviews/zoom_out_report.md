# Goldfish Review Report

**Target:** `docs/designs/asynchronous-document-processing.md` (lines 1–1157)
**Context:** `docs/srs.md` (433 lines)
**Mode:** REVIEW — Stage 5, Initial Zoom Out Review
**Lens:** `egm-zoom-out` — skeptical architect: altitude discipline, YAGNI, minimalism, reuse

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-zoom-out` | completed |

## Verdict

The document is technically literate and argues its cases, but it fails the altitude test in both
directions simultaneously: roughly 40% of it is file-level implementation instruction that belongs
in a separate plan, while the decisions that *do* belong at this altitude are unjustified or
deferred. Two of the three mechanisms the document exists to introduce — the durable retry path and
the per-attempt audit trail — do not survive contact with the document's own SQL and schema. The
central architectural change (RabbitMQ) is justified by a latency benefit that the document's own
reconciler already provides, and the primary retrieval SLA is stated as a goal, contradicted by a
CUJ, and then declared unresolved.

---

## Prioritized Findings (Blockers → Major → Nits)

### 1. Status-reset transitions never clear the lease, and the design's own claim guard then blocks the rows they produce — Severity: 🔴 Blocker
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L270–286` (claim SQL), `L386–396` (error handling), `L139–147` (CUJ 6), `L303–311` (exhaustion SQL), `L59–61` (Goal 2)
* **Discrepancy Description**: One root cause, three symptoms. The claim predicate requires `status IN ('queued','retrying') AND (lease_expires_at IS NULL OR lease_expires_at < now())` — a guard the design deliberately tightened beyond the SRS. No transition in the document ever clears `lease_expires_at`.
  * **(a) Transient retry is unreachable.** A worker that fails at attempt 1 leaves a 900 s lease live (`L273`). `schedule_retry` sets only `retrying` + `next_retry_at` (`L388`). The reconciler republishes after ~20 s; the claim matches no row; the message is acked as a duplicate. The `2^attempts × 10 s` backoff (`L388`) is overridden by the lease, so retries stall for 15 minutes and the backoff constant is decorative.
  * **(b) Replay produces an undispatchable, unclaimable row.** CUJ 6 resets `status`, `attempts`, `lease_epoch`, `next_retry_at` — not `lease_expires_at` or `dispatched_at` (`L145`, `L869`). The replayed job is skipped by `dispatch_pending` for two minutes (`L325–327`) and refused by the claim for up to fifteen.
  * **(c) Exhaustion is delayed.** `expire_exhausted` also requires an expired-or-null lease (`L310`), so a job that exhausts its budget while holding a live lease stays `retrying` for the remainder of that lease, publishing no-op messages the worker counts as duplicates.
* **Rationale & Recommendation**: The document's third stated consequence — "relying on the broker's retry timer … loses the retry" (`L51–53`) — is replaced by a 900 s stall, and Goal 2 (`L59–61`) quietly recalibrates "never lose an accepted upload" to "within one lease period plus one reconciler interval", which contradicts the 120 s P95 and makes retry latency an order of magnitude worse than designed. Fix at one point: every non-terminal transition (`schedule_retry`, `replay`) clears `lease_expires_at` (and replay clears `dispatched_at`); `expire_exhausted` drops its lease condition; and Goal 2 is restated in terms of the retry budget, not a lease period. Add the corresponding assertions to `test_job_state_retry.py` and `test_dispatch_outbox.py`.

### 2. RabbitMQ is justified by a recovery-latency benefit the design's own reconciler nullifies — Severity: 🔴 Blocker
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L17–21`, `L342–349`, `L476–480`, `L523–537` (Alternative C), `L673` (divergence #1)
* **Discrepancy Description**: The stated reason to replace Redis is that redelivery "happens when a consumer's connection drops" rather than after a global `visibility_timeout`, "so recovery does not wait out a global `visibility_timeout` sized for the lease" (`L476`). But the design's actual recovery path is the reconciler republishing after *lease expiry* — 900 s in either broker design (`L394`, `L303–311`). Early redelivery under RabbitMQ produces a message the claim rejects and the worker discards. The latency the migration buys is spent entirely on duplicates the system throws away, because the claim guard (finding 1) refuses work until the lease dies.
* **Rationale & Recommendation**: Alternative C is rejected on a premise the rest of the document invalidates, and its own "flips if" clause (`L535–537`) concedes the trade is conditional. In exchange for that discarded duplicate the system gains: a second stateful service with quorum-queue disk and memory sizing, a management-plugin HTTP dependency for one gauge, `mandatory`-publish and return-handler handling, explicit queue-type declarations, and a broker-swap migration with no message-level rollback (`L621–624`). Either produce a numeric comparison that RabbitMQ actually wins (mean recovery time, duplicates-with-work rate) or keep the SRS broker and ship only the reconciler — the minimal change that satisfies every stated goal. As written, the document pays for broker operations *and* database-driven recovery for the same property.

### 3. The per-attempt data model the document argues for is not the data model it specifies — Severity: 🔴 Blocker
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L38–43` (problem), `L193–197`, `L211–230` (`jobs` table), `L261–263`, `L452–455` (metrics)
* **Discrepancy Description**: The opening argument is that "a file and an attempt are different objects … each attempt has its own status, error, lease, and timing" (`L40–42`), and that without a job row "replay destroys the audit trail and double-counts metrics" (`L47`). The schema provides one mutable `jobs` row per document: retries increment `attempts` in place (`L273`), replay resets it (`L261`, `L866–870`). There is no row per attempt, so per-attempt timing, error and lease still vanish, and `documents_processed_total` still increments once per terminal transition (`L452`) — a replayed job that succeeds counts `done` twice for one document. Only the replay case is preserved, and only as an opaque `prior_state` JSONB blob.
* **Rationale & Recommendation**: The audit-trail problem is half-solved while the document claims it fully solved, and the schema contradicts the narrative it introduces. Choose: (a) make `jobs` genuinely one row per attempt — attempts append, a `current` marker or `MAX(attempt)` identifies the live one — and let retries create rows; or (b) keep one row and withdraw the claim that per-attempt status/error/timing survive, stating explicitly that metrics count attempts rather than documents. A reader implementing from `L40` will build a different schema than one implementing from `L211`.

### 4. The retrieval latency contract is undecided, and two sections state mutually exclusive contracts — Severity: 🔴 Blocker
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L66–67` (Goal), `L129–137` (CUJ 5), `L420–438`, `L489–493`, `L604–609`
* **Discrepancy Description**: Goal 6 is written with an unresolved either/or ("with reranking either inside that budget or explicitly excluded from it"). CUJ 5 commits to concrete, testable behaviour — top 10 reranked "under a 5-second budget" — which is 25× the 200 ms P95 target. Open Questions and the Performance NFR both restate the conflict and resolve nothing. The document therefore specifies a 5-second stage inside a 200 ms SLA, claims that SLA as a goal, and rules the conflict out of scope.
* **Rationale & Recommendation**: An open question is not a substitute for the decision this design exists to make, because the answer changes the component inventory: a warm reranker is a runnable service, a deployment target, and a credential/timeout budget, none of which appear in Components (`L151–163`). Decide one contract — either reranking leaves the synchronous path and Goal 6 becomes a retrieval-only target, or the SLO splits into `retrieval_p95` and `answer_p95` with rerank explicitly outside — then update Goal 6, CUJ 5, the retrieval diagram, and the NFR section to the same numbers and delete the open question. A goal containing "either … or" cannot be accepted or rejected.

---

### 5. The simplest queue alternative — PostgreSQL as the queue — is never evaluated — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L149–192`, `L313–350`, `L495–582` (Alternatives), `L780–791`, `L922–931`
* **Discrepancy Description**: The design already stores dispatch state in `jobs`, selects work with `FOR UPDATE SKIP LOCKED` (`L786–792`), serialises the reconciler with a PostgreSQL advisory lock (`L928`), and republishes retries from a database column. At that point a brokerless worker loop — claim due rows directly, optionally waking consumers via `LISTEN/NOTIFY` — is the obvious lower-complexity baseline, and it is absent from six alternatives that all assume a broker exists.
* **Rationale & Recommendation**: Add an Alternative G: "PostgreSQL is the queue." It removes Celery, the broker, the beat process, publisher confirms, `mandatory`/return handling, queue topology, quorum-queue disk sizing, and the duplicate-delivery-as-steady-state narrative. Either reject it with numbers (poll latency against the 120 s P95, worker wakeup cost, throughput ceiling at one million chunks) or adopt it as the v1 design. Its absence means the cheapest option that meets the goals was never on the table.

### 6. Half the document is an implementation plan at the wrong altitude, and it duplicates the design section it is drifting from — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L694–1157` (30 files, 44 numbered items, Verification Plan)
* **Discrepancy Description**: The document continues past the design into function signatures with return types (`L749–755`), Celery configuration keys (`L895–903`), `/tmp/egm/{job_id}/{lease_epoch}/` (`L356`), `ruff`/`mypy` commands, an 80% coverage floor, `worker_max_tasks_per_child=50`, container image tags, and test-file names. Each of the 30 rationales restates a Technical Plan decision, so the document now carries two partially overlapping sources of truth — and they have already diverged (findings 8, 11, 15, 17, 20). The implementation section also silently introduces decisions never argued at design level (`tini`, `uv`, Alembic async env, `/healthz`, `status_url`, `httpx`).
* **Rationale & Recommendation**: Split into a design (problem, goals, components, data model, state machine, risks, rejected alternatives) and a separate implementation plan or ADR. This is not a formatting preference: the duplication is the mechanism by which the drift in findings 8–15 went unnoticed, and it prevents a reviewer from telling a settled architectural decision from a coding-task prescription.

### 7. Component inventory contradicts itself; the reconciler has no defined deployment identity and three single-flight mechanisms — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L151–163` (Components), `L975–979` (Dockerfile), `L981–992` (compose), `L922–931` (reconcile task), `L620–627`
* **Discrepancy Description**: `L153` says "four runnable processes". The Reconciler is listed as "a single leader-elected loop, **or** a Celery beat task" (`L159–160`) — an unresolved either/or at the top of the design. `L978` says one image runs "API, worker, and reconciler". Compose declares `api`, `worker`, `beat` and no `reconciler`. The implementation is a beat task that also takes `pg_try_advisory_lock`, a third answer to the same question. Four responsibilities are then piled onto this one component (outbox publish, retry republish, lease expiry, exhaustion) while the authoritative owner of "processing lease expired → next state" is never named. The process count is 4, 3, or 3-depending-on-section, and the single point of failure is acknowledged at `L625–627` without a fallback.
* **Rationale & Recommendation**: Pick one form — beat schedules and the advisory lock is the guard (then beat is the fourth process and the "leader-elected loop" option is deleted), or the reconciler is its own process with its own election (then beat is not a component). Make Components, Dockerfile and compose agree, state which process must never scale past one replica, and name the single owner of each of the four responsibilities.

### 8. Persisted fields have no writer: `progress`, `stage`, `correlation_id` are declared in the contract but never updated by any described flow — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L218` (`stage`), `L228` (`progress`), `L225` (`correlation_id`), `L351–375` (pipeline), `L446–448`, `L739–742`, `L849–855`
* **Discrepancy Description**: CUJ 1 promises that polling "moves `queued` → `processing` with a `stage`" (`L94–95`) and the schema stores `progress` 0–100, but no pipeline step sets either column, and `stage` appears nowhere in the worker's eight steps. `correlation_id` is described as "generated by the API, stored on the job, copied into Celery headers" (`L447`), yet the upload flow shows the document and job inserted in one transaction with no mention of it, and the SRS put it on `documents`, not `jobs` (divergence #2 doesn't record the move). `QueryRequest.top_k=3` (`L741`) also contradicts the fixed top-3 contract — a client-supplied knob the design never defines.
* **Rationale & Recommendation**: For every persisted field, state writer, reader and transition moment, or drop it from v1. At minimum, either define where `progress`/`stage` are written (or remove them from `JobStatusResponse`) and record the `correlation_id` column move as a divergence, or the status API ships fields that are permanently null — which the status route's own 50 ms P99 success will not reveal.

### 9. Admin replay is authorized by the same credential as anonymous uploads — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L721` (`API_TOKEN`), `L830–837` (`require_bearer`), `L139–147` (CUJ 6), `L256–257` (`audit_log.operator`)
* **Discrepancy Description**: CUJ 6 presupposes "an operator holding a token", and `audit_log.operator` records a "token label or caller identity". Configuration defines exactly one credential, `API_TOKEN`, and `/v1/admin/...` uses the same `require_bearer` dependency as uploads. Any client that can upload can replay jobs — and forge the operator field that the audit trail exists to make trustworthy.
* **Rationale & Recommendation**: This is a design decision made by omission. Either add a distinct admin credential to the contract (and to `Settings`, `deps.py`, `.env.example`, and the divergence table), or state plainly that replay is available to every authenticated caller in v1 and remove `operator` from the audit contract. The current text implies a role model the implementation does not provide.

### 10. NFR-SEC-04 (S3 server-side encryption) is dropped without a divergence entry — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L589–602` (Security and privacy), `L771–779` (`storage.py`), `L666–692` (Divergences)
* **Discrepancy Description**: The Security section is introduced as complete coverage of the risks the design carries, and the Divergences table is introduced as the record "so a later reader does not rediscover the difference as a defect" (`L668–669`). The SRS requires SSE-S3 or SSE-KMS on the bucket; the design never mentions encryption at rest, bucket policy, or SSE headers, `put_original` takes no encryption parameters, and the divergence table has no row for it.
* **Rationale & Recommendation**: Either add SSE to the storage contract (simplest: bucket-default SSE-S3, asserted once, plus a divergence row if SSE-KMS is dropped) or add a divergence row explaining why it is out of scope. A silent absence inside the one section that claims to enumerate security risk is worse than a documented gap.

### 11. Two gauges have contradictory sources of truth, and the RabbitMQ management API appears in no config, credential, or component list — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L456–459` (DLQ is a query), `L958–969` (metrics), `L713–723` (`Settings`), `L981–992` (compose), `L1125–1126` (AC-08 test)
* **Discrepancy Description**: Two separate inconsistencies with the same root. First, `dlq_size` is defined as `count(*) WHERE status = 'failed'` ("the dead-letter queue is a state, not a queue"), and then listed among the gauges maintained by "a background updater … reading from the RabbitMQ management API rather than guessing from the table". The same document says the opposite in two places, and AC-08's test depends on which is true. Second, `queue_depth` makes the API process depend on the broker's HTTP interface, yet `Settings` has only `BROKER_URL` (`amqp://`) — no management URL, port, user or password — and the background updater's behaviour when that endpoint is unreachable is unspecified. The document's own rationale for `config.py` is NFR-MAINT-01, "readable in one place"; this is the one setting introduced and not declared.
* **Rationale & Recommendation**: State the source per metric in a table: `dlq_size` from the database count, `queue_depth` from the broker (or drop the gauge and use `rabbitmq_prometheus` to avoid the updater thread entirely). Add the management endpoint and credentials to `Settings` and `.env.example`, specify the refresh interval, and specify what the gauge reports when the source is unavailable.

### 12. Deferred tenant isolation is described four different ways and is nowhere actionable — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L77–80` (Non-Goals), `L441–444` (query scope), `L591–594` (NFR), `L659–660` (Future Improvements), `L687` (divergence #15)
* **Discrepancy Description**: Non-Goals calls it "a blocking prerequisite, not a feature". The NFR section repeats "a blocking prerequisite, not a backlog item". Future Improvements lists it as a future improvement beside lease heartbeat and document versioning. Divergence #15 lists it as a settled divergence. The same item is therefore simultaneously excluded from v1, a release blocker, and backlog, while the query endpoint still searches the whole corpus by default (`L441–443`).
* **Rationale & Recommendation**: Give it one status and one home. If it gates release, put it in a "must close before exposure" section with the concrete trigger (the query endpoint leaving the trusted network) and delete it from Future Improvements. If it is v1 scope, put the tenant column in the data model. Four restatements without a status is how an item gets assumed owned by someone else — the exact failure the wording is trying to prevent.

### 13. The divergence table conflates required correctness fixes with unapproved scope changes, and omits external-contract impact — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L666–693` (16 rows), `L211–244`, `L445–460`, `L839–889`, `L958–970`
* **Discrepancy Description**: Several divergences are correctness fixes the SRS's own goals require (separate job row, epoch fencing, no countdown retry, lease-vs-time-limit ordering, idempotent chunk key). Others are product and operational scope changes with real cost: broker swap and Redis removal, new replay semantics, a new `audit_log` table, removal of the SRS-required `celery_tasks_total` (`L686`), `/metrics` becoming unauthenticated (`L685`), dropping the required `embedding` queue against NFR-SCAL-02 (`L680`), `file_hash` becoming unique (changing dedupe semantics), and the S3 key-format change. All are presented as "settled during drafting", so a reviewer cannot distinguish "this was necessary" from "this was convenient", and none records consumer or operator impact.
* **Rationale & Recommendation**: Split into "correctness fixes required by the SRS's own goals" and "scope changes requiring explicit approval", and for each externally observable change add a one-line impact note (API body, auth, metric name, queue name, storage key). Keep SRS-required metric and queue names as aliases where cheap rather than silently superseding a stated requirement.

### 14. No phased vertical slice: a documentation-only repository becomes a full production stack in one pass — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L694–698`, `L694–1157`, `L1136–1157` (Verification Plan)
* **Discrepancy Description**: The plan's own premise is "the repository currently contains only requirements documentation. Every file below is a creation" — and what follows is API, worker, beat/reconciler, Postgres + pgvector, RabbitMQ, S3, OpenTelemetry, Prometheus, Grafana, Alembic, CI, and eleven test modules, all at once. The Verification Plan validates the finished stack (compose up, four drills) with no intermediate gate. Nothing proves the durable upload → claim → process → status path before tracing, reranking, replay, and broker drills are added on top.
* **Rationale & Recommendation**: Define phases with acceptance gates: (1) upload → persisted job → worker → status, passing AC-01; (2) retries, lease expiry, replay, passing AC-03/04/05; (3) retrieval, passing AC-06; (4) observability and hardening, passing AC-07/08. Deferrer components — rerank, admin replay, Grafana, tracing — become explicit "not in phase 1" entries rather than simultaneous deliverables.

### 15. The dispatch fast path is described three different ways, and the 250 ms confirm wait sits inside a 500 ms P99 with undefined blocking semantics — Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L313–341`, `L780–791`, `L844–848`, `L678` (divergence #11)
* **Discrepancy Description**: `L320` says "after commit, the API publishes"; `L339` says `transaction.on_commit` "remains only as the fast path"; `L846` says "best-effort publishes after commit"; `dispatch.py` contains no `on_commit` hook at all. Whether the request blocks on the broker confirm (250 ms of a 500 ms P99 budget, `L321`), fires and forgets, or defers to the reconciler entirely is not stated, and the answer determines both the latency headroom and the failure semantics. The document also says the API "does not publish inside that transaction" and then that the fast path is a `transaction` hook — those cannot both be the same mechanism.
* **Rationale & Recommendation**: Write one sequence: commit → (a) return 202 immediately and let the reconciler dispatch, or (b) await a 250 ms confirm inside the request with a declared latency budget. Delete the other wording and the `on_commit` reference if it is not used. Note the confirm wait explicitly against NFR-PERF-01, since half the p99 budget is currently unaccounted for.

---

### 16. Document length and section weighting are inverted relative to what a design review needs — Severity: 🟢 Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** Whole document; `L9–493` (design) vs `L694–1157` (implementation)
* **Discrepancy Description**: ~700 lines of design, ~460 lines of file-level instruction, and no single page a reader can use to evaluate the architecture. Four appendices (Alternatives, Divergences, Implementation Plan, Verification Plan) restate each other.
* **Rationale & Recommendation**: Aim for roughly 250–350 lines: problem, goals, non-goals, components, data model, state machine, risks, and decisions with their rejected alternatives. Everything from `L694` moves out.

### 17. The implementation plan claims 30 files but numbers 44 items, and one item bundles two paths — Severity: 🟢 Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L696–698`, `L1010`
* **Discrepancy Description**: The section opens "Every file below is a creation", then runs to item 44; item 31 creates `alembic.ini` and `migrations/env.py` at once; items 34–44 are tests and CI rather than application files. Neither the count nor the scope statement is checkable.
* **Rationale & Recommendation**: One item per file, and a stated total that matches. If tests and CI are in scope, say so in the opening sentence.

### 18. SRS "semantic chunking" is silently dropped, and the chunker is the only stage with no build-versus-reuse argument — Severity: 🟢 Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L364`, `L71–75` (Non-Goals), `L666–692` (Divergences)
* **Discrepancy Description**: FR-PRO-02 requires semantic chunking; the design specifies "512–1024 tokens with overlap", which is fixed-size. The change is not in the divergence table. Every other stage either reuses a black box (MinerU/Docling) or is argued as a deliberate component decision; chunking both changes a requirement and receives no decision, while owning retrieval quality and a chunk-boundary test burden.
* **Rationale & Recommendation**: Add a divergence row ("semantic chunking → fixed-size with overlap") with the reason, or specify semantic chunking. In the same place, state whether an existing text-splitter library is used or the splitter is written in-house — the only place in the design where "build it ourselves" is assumed without being said.

### 19. CUJ 2 asserts `attempts` equals the number of claims, which the claim predicate makes false — Severity: 🟢 Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L106–109`
* **Discrepancy Description**: A discarded duplicate delivery "claims no row", so `attempts` is not incremented. `attempts` equals the number of *successful* claims, not deliveries — and this sentence is the assertion `test_worker_crash.py` will be written against (`L1114`).
* **Rationale & Recommendation**: Reword to "attempts equals the number of successful claims" and assert that, so the recovery test tests a property that holds.

### 20. `routes_jobs` "maps internal states to the public five", but the schema's five states already are the public five — Severity: 🟢 Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L849–855`, `L217`, `L193–204`
* **Discrepancy Description**: The mapping is either a no-op or implies an internal state set the data model never defines. Elsewhere the document treats `jobs.status` as client-visible (CUJ 1 polls it; the CHECK constraint is "five states").
* **Rationale & Recommendation**: Delete the mapping or define the internal states it maps from. If the intent was to hide `retrying`, say so and specify what clients see — that is a real API decision currently undocumented.

### 21. A code-structure constraint is listed as a product goal — Severity: 🟢 Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L68–69`
* **Discrepancy Description**: "Keep every state transition in one service class" is NFR-MAINT-02 restated as a system goal beside latency and durability targets. It is an implementation constraint, not an outcome the system delivers, and it cannot be failed in a way the verification plan detects.
* **Rationale & Recommendation**: Move it next to the `job_state` module decision. Every item left in Goals should be something the verification plan can fail.

### 22. SLOs rest on three unmeasured external latencies and three overlapping timing systems, with no measurement gate — Severity: 🟢 Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L62–68` (Goals), `L398–419` (timing budget), `L604–615` (Performance), `L483–494` (Open questions)
* **Discrepancy Description**: The 120 s P95 is admitted unvalidated (`L610–612`), and parser throughput, embedding latency, reranker latency and object-store transfer are all unknowns, yet no per-stage budget exists and no pre-implementation measurement is scheduled. Separately, three independent timing systems govern the same work — broker delivery, lease expiry, and `next_retry_at` — with no statement of which one wins (finding 1 is the consequence).
* **Rationale & Recommendation**: Add a measurement spike before the SLOs are treated as commitments, a per-stage budget (download / parse / chunk / embed / persist / retrieve / rerank), and one sentence declaring the precedence order among the three timers.
