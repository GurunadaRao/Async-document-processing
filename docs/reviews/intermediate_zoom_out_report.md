# Goldfish Review Report — Intermediate Zoom Out (Stage 8)

**Target:** `C:\Users\gurun\Documents\PROJECTS\active\V-MAX\docs\designs\asynchronous-document-processing.md` (939 lines, full file including implementation plan)
**Mode:** REVIEW — Stage 8, Intermediate Zoom Out
**Lens:** `egm-zoom-out` (skeptical architect: altitude discipline, YAGNI, minimalism, reuse)

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-zoom-out` | completed |

## Inputs Read

- `docs/reviews/zoom_out_report.md` (Stage 5, 22 findings)
- `docs/reviews/comprehension_report.md` (Stage 6, 18 findings)
- `docs/reviews/critic_report.md` (Stage 7 consolidated, 45 findings)
- `docs/designs/asynchronous-document-processing.md` (target, sampled across architecture + divergence + implementation plan)
- `docs/reviews/standards/feature-spec-standard.md`

## Scope Note

The target document was not edited since Stage 5. This report does not restate prior findings. It classifies them by cause, judges the document's own mitigations, and names the decision the document avoids.

---

## Question 1 — Structural Findings vs. Symptoms (Root Causes)

### Root Cause A (structural): No canonical execution model

The document never defines one authoritative execution model. It leaves four load-bearing questions unanswered or answered inconsistently: what the unit of execution is (job row vs. attempt row), what the legal state/transition set is, which component owns each transition, and which side effects are fenced by the same authority as the status transition.

**Genuinely structural (would remain wrong after copy edits):**

| Prior IDs | Why structural |
| --- | --- |
| C-04 / ZO3 / CR1 / ST B-01 | "One job is one attempt / one row per attempt" conflicts with in-place `attempts` increment, replay reset, stable `job_id`, and CUJ 4. This is not wording; it determines the schema, API identity, audit semantics, and metric meaning. |
| C-01 / DS B1 | Chunk writes are keyed by `document_id` with no epoch/job fence. The document claims stale-worker safety but enforces it only on `jobs.status`. The safety invariant is unimplemented where data is actually mutated. |
| C-03 / CR2 / DS B3 | Expired `processing` rows have no selector/owner. Recovery is promised in CUJs/text but no component performs it. |
| C-20 / CR4 / SR M12 | No canonical state/transition table. Five states are implied, `stage` overlaps terminal meaning, and "maps internal states to the public five" invents a mapping with no source model. |
| C-28 / ST B-04 / DS M18 | Chunk idempotence is specified two incompatible ways (delete+insert vs. upsert) and delete makes cited `chunk_id`s unstable. This is a data-contract decision, not phrasing. |
| C-06 / ZO7 / CR11 / CR12 | Reconciler identity/deployment/process count is undecided. Recovery correctness is assigned to a component whose form is "loop or beat task" and whose compose/Dockerfile/process count disagree. |

**Symptoms of Root Cause A (would fall out once the execution model is defined):**

- C-02 / ZO1 / CR3 / DS B2 — retry/replay do not clear lease; the claim predicate then blocks the rows they produce. Symptom of missing transition rules.
- C-15 — replay leaves stale fields and has no failed-only guard. Symptom of missing transition definition.
- C-17 — dispatch selector ignores `next_retry_at`; 2-minute staleness consumes budget. Symptom of undefined dispatch/retry state semantics.
- C-18 / CR8 / DS M5 — per-class retry budgets/heavy queue exist in prose but not in state/model. Symptom of missing transition/schema for retry classes.
- C-12 / CR5 — `progress`/`stage`/`correlation_id` have no writers. Symptom of undeclared state-field ownership.
- C-44 / DS N4 — replay double-counts metrics. Symptom of undefined attempt/document metric unit.
- C-37 / CR13 — response/error contract ambiguity. Symptom of no canonical external state projection.

### Root Cause B (structural): Component inventory is used as a substitute for proven invariants

The document names components (API, worker, reconciler, RabbitMQ, Postgres, S3, reranker) and declares properties ("durable", "at-most-one effective execution", "never lose", "200 ms P95") but does not prove those properties end-to-end. Where a proof would require a mechanism, the document inserts a component name or an operational note.

**Genuinely structural:**

| Prior IDs | Why structural |
| --- | --- |
| C-07 / ZO2 / DS B5 | RabbitMQ is justified by "recovery when connection drops", but the design's own claim/lease makes early redelivery useless until lease expiry. The broker swap does not buy the stated recovery property; it adds a stateful service. |
| C-08 / ZO4 / DS B4 | Retrieval latency is two incompatible contracts (200 ms P95 goal vs. 5 s rerank CUJ/NFR conflict). This changes component inventory (warm reranker service, budgets, SLO split). |
| C-09 / CR10 | "BM25" over `tsvector`/GIN is not the named mechanism. The acceptance criterion depends on a ranking behavior the chosen storage primitive does not provide. |
| C-10 / DS B6 (prompt-injection half) / ZO12 | The query endpoint exposes unscoped corpus access and injects retrieved text into an LLM without a trust boundary. "Trusted network" is not an enforcement mechanism. |
| C-21 / ZO10 / ZO13 / DS M16 | Required SRS items (SSE/NFR-SEC-04, AC-08/FR-OBS-04, MAINT-03, queue/metric names) are dropped or contradicted without an approved divergence/impact record. This is a governance failure, not a wording gap. |

**Symptoms of Root Cause B:**

- C-11 / CR6 / ZO11 — worker metrics have no scrape path; gauge sources contradict. Symptom of observability declared without a data-flow invariant.
- C-16 / DS M2 / DS M3 — reconciler has no interval/HA/index/overlap spec. Symptom of "loop exists" standing in for a recovery proof.
- C-22 / C-26 / C-27 / C-30 / DS M1/M6/M7/M8/M14 — capacity/latency claims lack measurement model. Symptom of targets stated without workload math.
- C-29 / ZO10 / DS M15 — `/metrics` exception, missing TLS/SSE/credential story. Symptom of security listed as notes, not a boundary model.
- C-19 / ZO16 / SR repeats — repeated arguments drift. Symptom of missing canonical decisions; repetition is used to compensate.

**Not primarily caused by A or B (independent structural/contract gaps):**

- C-13 / DS M4 — concurrent upload orphan S3 object / conflict path.
- C-14 / DS M20 — `file_hash UNIQUE` + "return existing job" makes a failed document unrecoverable by clean re-upload.
- C-23 / DS M11 — no lifecycle/retention/erasure/restore ordering.
- C-24 / DS M12 — parser attack surface unbounded inside 100 MB limit.
- C-25 / DS M19 — temp-dir leak on kill.

---

## Question 2 — Did the Document's Own Mitigations Mitigate Anything, or Relocate Risk?

| Mitigation (as written) | Judgment | Evidence |
| --- | --- | --- |
| **Reconciler** (`L159-160`, `L313-341`, `L625-627`, `L922-931`) | **Relocates risk; partially mitigates only the narrow "publish lost after commit" case.** | It is named as the durability guarantee, but its identity is unresolved (leader loop / beat task / separate process), it has no interval/SLO/HA/overlap/batch/index contract (C-06, C-16), and it omits the critical expired-`processing` recovery path (C-03). It also makes duplicate delivery normal while the claim predicate rejects those duplicates (C-02/C-17), converting "fast recovery" into discarded work. The alert (`reconcile_lag_seconds`) is detection, not recovery. Net effect: a single point of failure that gives the document permission to leave other paths underspecified. |
| **Divergence table** (`L666-693`) | **Relocates accountability; creates false closure.** | It records differences but does not classify them as correctness fixes vs. product/operational scope changes, does not record consumer/operator impact, and omits required SRS items (SSE/NFR-SEC-04, `celery_tasks_total`/FR-OBS-03 impact, embedding queue decision quality) (C-21, C-29). It labels contested choices "settled during drafting" (e.g. broker swap, dispatch guarantee, DLQ-as-state) while the underlying mechanics remain contradictory (C-07, C-06, C-11). A table that says "settled" without an approval/impact boundary is not mitigation; it is a waiver log with no authority. |
| **Open Questions** (`L482-494`) | **Relocates unresolved contract decisions; does not mitigate them.** | The reranker/200 ms item is not an open question: the document already commits to both a 200 ms goal and a 5 s rerank CUJ, then declines to pick (C-08). Lease renewal is real but lacks trigger/owner/bound. Embedding migration notes visibility but omits the dimension/index-mixing consequence already implied by schema (C-42/CR17). The section functions as a parking lot for decisions that would force component/SLO changes. |
| **15-minute lease** (`L273-276`, `L398-418`) | **Relocates the timer; currently creates the failure mode.** | The lease is meant to bound stale ownership, but no transition clears `lease_expires_at` on retry/replay and `expire_exhausted` requires an expired lease (C-02). The result: a 20/40 s backoff becomes up to 15-minute stalling, replay is undispatchable, and exhaustion is delayed. The lease also does not protect chunk writes (C-01). As specified, it is a global cooldown masquerading as a safety bound. |
| **"Trusted network" position** (`L77-80`, `L441-444`, `L591-594`, `L659-660`, `L687`) | **Relocates risk to an unenforced deployment assumption.** | The same item is called non-goal, blocking prerequisite, future improvement, and settled divergence (C-12/ZO12). The query endpoint still searches the whole corpus by default and accepts no tenant boundary; replay uses the same credential as upload (C-15); retrieved text is injected into the LLM context with no trust boundary (C-10). "Trusted network" is a label, not a control: no network enforcement, no auth split, no threat model, no release gate owner. |

**Net mitigation verdict:** None of the five mitigations closes its target risk as written. The reconciler and lease are load-bearing mechanisms that fail on their own edge cases; the divergence table and open-questions section convert unresolved decisions into documented indecision; the trusted-network position externalizes an authorization problem without a control.

---

## Question 3 — The Single Decision the Author Is Avoiding

### The avoided decision

**The author is avoiding deciding that PostgreSQL is the authoritative execution ledger and that every correctness property must be proven as a database state transition (with any broker treated only as an at-most-once wake-up hint).**

The document behaves as if this were already true: the jobs table is the outbox (`L313-317`), retries are stored in `next_retry_at` (`L394-396`), DLQ is a status (`L457-459`), the reconciler lock is a Postgres advisory lock (`L475-476`, `L928`), claims/fences are SQL (`L270-311`). But it refuses to follow the decision through. Instead it keeps RabbitMQ as a rhetorically co-equal recovery mechanism (`L17-21`, `L342-349`, `L472-480`), leaves the reconciler's form undefined, and never writes the complete state machine that a DB-authoritative design requires.

This one avoidance explains the two root causes: without DB-authoritative state-machine commitment, transitions are incomplete (Root Cause A); with broker rhetoric still present, component names substitute for invariant proofs (Root Cause B).

### What the document would look like if the decision were made

1. **One "Execution Model" section replaces scattered CUJs/SQL/prose.** It would contain: entity definitions (`document` = immutable content; `job` = current execution record; `attempt` = either the same row's epoch counter or a separate row — pick one), a complete transition table (`from_state, event, guard, writes, clears lease?, clears dispatched_at?, emits metric, fenced by epoch?`), and the rule "every non-terminal transition clears `lease_expires_at`; only `processing` carries a live lease."
2. **Recovery becomes one owned loop, not a personality.** A single reconciler process/task (pick one; name it in Components/compose/Dockerfile) would own four named queries: dispatch undispatched queued/retrying, republish due retries, reclaim expired processing, fail exhausted. Each query, its index, interval, batch limit, and overlap guard would be specified. No "loop or beat task" either/or.
3. **The broker would be demoted to a wake-up channel.** The document would either (a) evaluate and reject "Postgres is the queue" with numbers (Alt G), or (b) adopt it. If RabbitMQ remains, its justification would be wake-up latency/throughput, not correctness; delivery would be explicitly at-least-once and disposable; all recovery bounds would be stated in lease/reconciler terms; queue topology/confirm/mandatory would be implementation detail, not architectural pillar.
4. **Fencing would be defined as an invariant over all side effects.** The epoch guard would cover the status write and the chunk/result commit boundary (same transaction, same guard), or the design would explicitly choose a compensating strategy. "At-most-one effective execution" would be testable.
5. **The retrieval contract would be split into decidable SLOs.** `retrieval_p95` (embed+search+fuse) and `answer_p95` (rerank+LLM) would be separate budgets with reranker placement fixed. The open question would disappear.
6. **The document would shrink to a design.** ~250–350 lines: problem, goals/non-goals, execution model, data model, component/runtime topology, API contract, risks/mitigations with owners, alternatives (including no-broker baseline), divergences classified by approval/impact. The 44-item file plan would move to an implementation plan after the state machine is correct.

---

## Prioritized Findings (Blockers → Major → Nits)

### Root Cause A — No canonical execution model - Severity: 🔴 Blocker
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L38-54`, `L193-264`, `L270-311`, `L386-396`, `L694-939` (state machine absent; `job_state.py` responsibilities listed without transition spec); reinforced by C-01..C-04, C-12, C-15, C-17, C-18, C-20, C-28, C-37, C-44.
* **Discrepancy Description**: The document specifies SQL fragments, CUJs, a schema, and a module name, but no canonical transition table. Entity identity (job vs attempt), lease lifecycle, fenced side effects, stale-field cleanup, and retry-class semantics are all derivable only by inference, and the inferences conflict.
* **Rationale & Recommendation**: This is the generator for most Stage 5-7 findings. Copy edits cannot fix it because the code-level artifacts (claim SQL, replay SQL, CUJs, schema, tests named) encode different machines. Add a single transition table and make every SQL/CUJ/test reference it; delete any behavior not representable in that table.

### Root Cause B — Component inventory substitutes for invariant proofs - Severity: 🔴 Blocker
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L17-27`, `L151-192`, `L313-350`, `L420-480`, `L495-582`, `L604-636`; reinforced by C-06, C-07, C-08, C-09, C-10, C-11, C-16, C-21, C-22, C-26, C-29.
* **Discrepancy Description**: The design asserts durability, at-most-once effect, recovery bound, observability, and latency targets by naming components. The mechanisms do not prove the properties: broker recovery is neutralized by the lease, fencing covers status but not chunks, metrics have no transport, reconciler has no ownership/HA, and SLOs lack workload math.
* **Rationale & Recommendation**: For each claimed invariant, require one end-to-end proof path: trigger, authoritative state write, fenced side effect, recovery owner, and observable signal. Remove or demote components that do not participate in a proven invariant.

### The avoided decision — DB-authoritative execution ledger vs broker-rhetoric hybrid - Severity: 🔴 Blocker
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** Whole document; especially `L17-21`, `L313-350`, `L457-480`, `L523-557`, `L625-635`, `L673`, `L683-684`, `L690-692`.
* **Discrepancy Description**: The document already implements DB-as-authority in substance (outbox=row, SQL claim/fence, SQL retry schedule, DB DLQ, advisory lock) but justifies and sizes the system around broker-mediated recovery. It neither commits to Postgres-first execution semantics nor evaluates the no-broker baseline (missing Alt G). The result is dual complexity with neither model completed.
* **Rationale & Recommendation**: Make the decision explicitly. Default recommendation from evidence in the document: Postgres is authoritative; broker is an optional wake-up optimization; recovery bounds are defined in DB/lease terms. Then re-evaluate RabbitMQ against Alt G on measured wake-up latency/throughput, not on a recovery claim the claim predicate invalidates.

### Reconciler mitigates dispatch loss but relocates recovery correctness risk - Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L159-160`, `L313-341`, `L342-349`, `L398-418`, `L625-627`, `L922-931`.
* **Discrepancy Description**: The reconciler is credited with "guarantee", lease expiry handling, retry republish, and exhaustion, but it is undefined as a runtime, misses expired `processing` reclaim, and depends on selectors/leases that block the work it republishes. Its lag alert detects failure after the fact.
* **Rationale & Recommendation**: Narrow its claim to what it actually proves. Specify one runtime owner, four explicit queries/transitions, idempotency/overlap rules, interval, batch size, and indexes. Do not call it a recovery guarantee until expired-processing reclaim and lease-clearing transitions exist.

### Divergence table creates false closure over unapproved/incorrect scope changes - Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L666-693`.
* **Discrepancy Description**: "Settled during drafting" mixes required correctness fixes with scope/contract changes (broker swap, Redis removal, replay semantics, audit table, metric/endpoint auth changes, queue/key changes) and omits required SRS deltas (SSE, queue/metric names). No impact or approval column.
* **Rationale & Recommendation**: Split into "Required by SRS/correctness" and "Product/ops scope change requiring approval". Add columns for external impact (API/auth/metric/queue/storage/ops) and approval/status. Remove "settled" for items whose mechanics are unresolved.

### Open Questions are used to park contract conflicts - Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L66-67`, `L129-137`, `L420-438`, `L482-494`, `L604-615`.
* **Discrepancy Description**: The reranker/SLO conflict is a decided-by-omission contract break, not an open question. Lease renewal and embedding migration lack triggers/owners and omit known consequences (dimension mixing, reindex plan).
* **Rationale & Recommendation**: Keep only genuine open questions with owner, trigger, and decision deadline. Promote contract conflicts (retrieval/rerank SLO, tenant exposure gate) to required decisions with acceptance criteria.

### The 15-minute lease relocates timeout risk into the state machine - Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L270-311`, `L386-418`, `L139-147`.
* **Discrepancy Description**: The lease is presented as a safety bound, but because transitions do not clear it and expired processing is not reclaimed, it acts as a 15-minute global cooldown on retry/replay/exhaustion and still does not fence chunk side effects.
* **Rationale & Recommendation**: Define lease as "ownership window for active processing only". Clear it on every non-processing transition; reclaim expired processing explicitly; never use it to block a queued/retrying row except through a defined reclaim path. Add tests for retry-before-lease-expiry and replay-before-lease-expiry.

### "Trusted network" / blocking-prerequisite language defers without enforcing - Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L77-80`, `L441-444`, `L589-603`, `L659-660`, `L687`, `L721`, `L830-837`.
* **Discrepancy Description**: Tenant isolation and operator privilege are described as prerequisites/non-goals/future work/divergence simultaneously. No enforceable control exists: one token for upload/admin, no tenant filter, no prompt-injection boundary, no release gate.
* **Rationale & Recommendation**: Pick one status. If blocking prerequisite, add a release gate section with concrete control (separate admin credential, mandatory tenant filter, network/auth enforcement, prompt-handling rule) and remove from Future Improvements. If deferred, state the explicit exposure constraint and residual risk; do not call it "blocking".

### Retrieval contract is structurally undecided and drives phantom architecture - Severity: 🟡 Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L66-67`, `L129-137`, `L420-438`, `L490-494`, `L604-615`.
* **Discrepancy Description**: The system goal, CUJ, NFR, and open question give different retrieval/rerank latency contracts. Component inventory omits the reranker service/model/runtime implied by the CUJ.
* **Rationale & Recommendation**: Decide and document one contract. Either exclude rerank/LLM from retrieval SLO and make answer generation asynchronous/optional, or define a two-stage SLO with owned reranker deployment and timeout budget. Update Goals, CUJ 5, diagram, NFR, and tests to the same numbers.

### Implementation-plan bulk obscures the missing design decisions - Severity: 🟢 Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `L694-939` (and plan continuation noted by Stage 5 through `L1157`).
* **Discrepancy Description**: The file-level plan creates a second source of truth before the execution model and contracts are decidable. This is a symptom of Root Cause B but also an independent review hazard.
* **Rationale & Recommendation**: Move the plan to a separate implementation document gated on an approved execution-model/state-table and API contract. Keep the design reviewable at architecture altitude.

---

## Counts

- 🔴 Blocker: 3
- 🟡 Major: 6
- 🟢 Nit: 1
- **Total:** 10

## Root Causes Identified

1. **Root Cause A — No canonical execution model.** The document lacks a single authoritative state machine/entity model (job vs attempt, legal transitions, lease lifecycle, fenced side effects, field owners). Most correctness findings (C-01/02/03/04/12/15/17/18/20/28/37/44) are symptoms or direct consequences.
2. **Root Cause B — Component inventory substitutes for invariant proofs.** The document asserts durability/latency/safety by naming components and mitigations, but does not prove end-to-end invariants (recovery owner, fenced side effects, metric transport, SLO math, security boundary). This yields contradictory broker/reconciler/observability/SLO claims (C-06/07/08/09/10/11/16/21/22/26/29).

## The One Avoided Decision

**Decide that PostgreSQL is the authoritative execution ledger and that correctness is defined by an explicit DB state machine; treat RabbitMQ (if retained) as an optional at-most-once wake-up hint, not a recovery authority.** 

If made, the document would collapse into a small design centered on a transition table, fenced side-effect rules, one reconciler owner, a real broker-vs-no-broker alternative, and separate retrieval/answer SLOs; the current lease/retry/reconciler/broker contradictions would become mechanically testable instead of rhetorically managed.
