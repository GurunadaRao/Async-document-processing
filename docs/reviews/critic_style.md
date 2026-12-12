# Critic Review — Style (Technical Copy Edit)

Target: `docs/designs/asynchronous-document-processing.md`, lines 1–693
Reviewer: Style Goldfish (Stage 7) · Date: 2026-12-10
Scope: hedging, passive evasion, marketing adjectives, decorative adverbs, dual-claim sentences, false-confidence claims, redundancy, unimplementable vagueness.

Counts: 🔴 4 · 🟡 14 · 🟢 13

---

## 🔴 Blockers

### B-01 — Attempt/job object model states three incompatible things
**Scope:** L41–42, L195–197, L211, L219
**Quotes:**
- L41–42: "each attempt has its own status, error, lease, and timing"
- L196: "one job is one attempt to process it"
- L211: "**`jobs`** holds execution state, one row per attempt"
- L219: "`attempts` INT | incremented on claim"

**Rationale:** Status, `last_error`, `lease_expires_at` and `started_at` exist only per job row and are overwritten on retry; `attempts` counts claims inside one row. So "each attempt has its own status, error, lease" is false, and "one job is one attempt" is contradicted by `attempts = attempts + 1`. This is the sentence the whole split-table argument rests on; a fresh reader cannot tell whether the unit of history is a job row or an attempt row.
**Replacement:** L41–42 → "one file can be retried three times and replayed once, and each *job* row carries only the latest attempt's status, error, lease and timing, so per-attempt history is lost unless a job row is created per attempt." L196 → "one job row is one processing attempt; `attempts` counts claims made against the current job row." L211 → "one row per job (replay creates a new job row)". Then state explicitly whether retry creates a row or increments a counter — the two claims at L196 and L219 must resolve to one.

### B-02 — "stays `retrying` forever" contradicts the reconciler guarantee
**Scope:** L382 vs L325–327, L394
**Quotes:** "A worker crash during backoff loses the retry while the row stays `retrying` forever." / "the reconciler selects `queued`/`retrying` rows whose `dispatched_at` is null or older than two minutes, publishes them"
**Rationale:** Under this design a `retrying` row with a stale `dispatched_at` is republished within two minutes by the reconciler, so it cannot stay `retrying` forever. The absolute is the load-bearing clause in rejecting the SRS retry mechanism; as written the reject argument is self-refuting.
**Replacement:** "A worker crash during backoff loses the retry unless the reconciler later republishes the row; the SRS design has no such path, so the row stays `retrying` indefinitely."

### B-03 — "A 50-page PDF takes minutes to parse" is asserted, then disowned
**Scope:** L31–32 vs L610–611
**Quotes:** "A 50-page PDF takes minutes to parse" / "It depends on the chosen parser's throughput for a 50-page PDF, which has not been measured."
**Rationale:** The problem statement's only cost figure is stated as measured fact; the NFR section states it was never measured. "Minutes" is also an unbounded quantity (2 or 40?). False confidence in the opening paragraph.
**Replacement (L31):** "A 50-page PDF is expected to take tens of seconds to minutes to parse (target: 120 s P95 end to end, unvalidated per Non-Functional Requirements)." Or move the unvalidated marker inline.

### B-04 — Two contradictory idempotence mechanisms for chunks
**Scope:** L245–246 vs L367–368
**Quotes:** "a second attempt upserts the same rows instead of appending duplicates" / "delete chunks for the document, insert the new set with `ON CONFLICT (document_id, chunk_index) DO UPDATE`"
**Rationale:** After a delete of all rows for the document, `ON CONFLICT` cannot fire; if upsert alone is sufficient the delete is destructive; if delete is required the upsert clause is dead code. Two mechanisms are named for one guarantee and neither is marked authoritative.
**Replacement (L245–246):** "The unique chunk key makes re-running a job idempotent: the delete-then-insert in step 7 leaves one row per `(document_id, chunk_index)`." L367–368 → keep one mechanism; drop either "delete chunks for the document" or the `ON CONFLICT` clause and state which handles the shrinking-chunk-count case.

---

## 🟡 Major

### M-01 — "the broker's retry timer" misnames a worker-memory countdown
**Scope:** L51–53 vs L379–382
**Quote:** "Relying on the broker's retry timer to move `retrying` back to `queued`…"
**Rationale:** Error handling states the timer "is held in the worker process, not in RabbitMQ". Same mechanism, two owners, one paragraph apart.
**Replacement:** "Relying on a Celery `countdown` to move `retrying` back to `queued`…"

### M-02 — Prometheus "cannot present a bearer token" is a false absolute
**Scope:** L595–597
**Quote:** "Prometheus cannot present a bearer token."
**Rationale:** Prometheus scrape config supports `authorization` / `bearer_token_file`. The real constraint is that the token would be static and co-located with the scrape config, which is a weaker claim.
**Replacement:** "The deployment's Prometheus instance has no credential rotation path for a bearer token; supplying one would place a long-lived static token in the scrape config."

### M-03 — "the fixed string" is undefined in scope
**Scope:** L136–137 (definition only at L816)
**Quote:** "Empty retrieval returns the fixed string without calling the model."
**Replacement:** "Empty retrieval returns `\"No relevant information found in the documents\"` without calling the model."

### M-04 — Component count does not match the list; reconciler/beat identity is unresolved
**Scope:** L153–163, L159, L625, L633
**Quotes:** "Four runnable processes share three data stores." / "**Reconciler** (a single leader-elected loop, or a Celery beat task)" / "The reconciler and beat are two more processes"
**Rationale:** Three processes are enumerated (API, Worker, Reconciler); the fourth is never named. L159 offers "loop **or** beat task" as alternatives, while L633 requires both to be deployed. Leader election is asserted with no mechanism.
**Replacement:** "Three runnable processes (API, Worker, Reconciler) and one scheduler (Celery beat) share three data stores." L159 → "**Reconciler** (a single instance elected via a PostgreSQL advisory lock, driven every `RECONCILE_INTERVAL_SECONDS` by beat)". Then make L625 consistent.

### M-05 — "immediately" used where a bound exists
**Scope:** L12, L102, L105
**Quotes:** "receives an accepted response immediately" / "the broker requeues the message immediately"
**Rationale:** The document has a 500 ms P99 figure for the first and a connection-drop condition for the second; "immediately" adds nothing and invites a wrong literal reading.
**Replacement:** L12 → "receives 202 within 500 ms P99". L102 → "the broker requeues the message when the connection drops".

### M-06 — CUJ 5 packs four claims and two unresolved numbers into one sentence
**Scope:** L134–136
**Quote:** "BM25 and vector search each return top 50, RRF with k=60 fuses them, top 10 go to the reranker under a 5-second budget, and top 3 reach the model."
**Rationale:** Four numbered stages with three different budgets in one sentence; "under a 5-second budget" sits adjacent to the 200 ms P95 goal with no reconciliation. Split into a list and mark which budget governs.
**Replacement:** Split into four bullets; annotate the reranker line "5 s timeout, excluded from the 200 ms retrieval P95 (see Open questions)".

### M-07 — Goal contains an unresolved fork, so it cannot be verified
**Scope:** L66–67
**Quote:** "with reranking either inside that budget or explicitly excluded from it."
**Rationale:** A goal with two mutually exclusive acceptance criteria cannot be tested. Record the decision or downgrade the line to an open question.
**Replacement:** "Answer a hybrid query in 200 ms P95 or less over one million chunks, excluding reranking; the cross-encoder runs under a separate 5 s budget."

### M-08 — Undefined infrastructure artifacts in the error table
**Scope:** L390, L391
**Quotes:** "retry once on the heavy queue" / "retry with a higher-memory queue route"
**Rationale:** Neither "heavy queue" nor "higher-memory queue route" appears anywhere in Components, Decisions, or the deployment list; an implementer cannot create a queue that is named only here.
**Replacement:** "retry on the `ingestion_heavy` queue (concurrency 1, 8 GB limit)" and "retry on the `ingestion_heavy` route; second `MemoryError` → `failed`", with both queues added to the Components section.

### M-09 — "coarse" progress with no update rule
**Scope:** L228
**Quote:** "`progress` SMALLINT | 0–100, coarse"
**Rationale:** "Coarse" is a non-value. No writer, cadence, or stage mapping is specified, yet CUJ 1 and Divergence 16 promise the field to clients.
**Replacement:** "`progress` SMALLINT | 0–100, set at stage boundaries: 10 claim, 30 download, 50 parse, 70 chunk, 90 embed, 100 done".

### M-10 — Chunk overlap size unspecified
**Scope:** L364
**Quote:** "Chunk to 512–1024 tokens with overlap"
**Rationale:** Overlap magnitude drives storage, reranker input length, and retrieval duplication; "with overlap" is unimplementable.
**Replacement:** "Chunk to 512–1024 tokens with 15% overlap (77–154 tokens)".

### M-11 — "adequate" retrieval performance with a circular trigger
**Scope:** L578–581
**Quotes:** "at one million chunks, pgvector with HNSW is adequate" / "query QPS exceeding what one Postgres primary can serve"
**Rationale:** "Adequate" is an unmeasured performance judgement; the revisit trigger is defined in terms of the same unmeasured capacity, so it can never be evaluated.
**Replacement:** "at one million chunks, pgvector with HNSW returns a 50-candidate ANN scan within the retrieval budget (see Performance, unvalidated)" / "query QPS above 200 sustained, or HNSW index size above 60% of instance RAM".

### M-12 — "at any realistic volume" is unmeasurable
**Scope:** L613–614
**Quote:** "which the single-row join satisfies at any realistic volume"
**Replacement:** "which the single-row join satisfies up to the query volumes in the Performance section; it is not a sizing driver."

### M-13 — "cannot collide" overstates a path-uniqueness argument
**Scope:** L356–359
**Quote:** "Nothing is shared between attempts, so two workers on one host cannot collide."
**Rationale:** Correctness rests on `{job_id}/{lease_epoch}` uniqueness; the absolute also fails if two claims ever reuse an epoch (replay resets are described at L144–146).
**Replacement:** "Attempts share nothing but the host filesystem; distinct `{job_id}/{lease_epoch}` paths keep two workers on one host from colliding."

### M-14 — Safety and acceptable-risk claims with no criteria or owner
**Scope:** L295–296, L417–418, L443, L621–624
**Quotes:** "fails this guard silently, which is the correct outcome" / "which is acceptable at the 50-page target size" / "which is acceptable only on a trusted network" / "leaves the schema in place, which is safe"
**Rationale:** Four subjective verdicts presented as conclusions, and two agentless obligations ("must be restricted at the network layer", "the deployment must") with no assigned owner.
**Replacement:** L295–296 → "fails this guard; the write affects zero rows and increments `stale_write_rejected_total`." L417–418 → "is within the accepted envelope for the 50-page target size (see Open questions)." L443 → "is permitted only inside the trusted network defined in Non-Goals." L623 → "leaves the schema in place; no rollback migration is provided." Assign owners: "the platform team must restrict `/metrics` at the ingress".

---

## 🟢 Nits

### N-01 — Rhetorical dichotomy in the overview
L19–21: "That split is the difference between a queue that usually works and a system whose state survives a crash." → "The split is what makes recovery depend on row state rather than on message lifetime."

### N-02 — "succeeds" is ambiguous
L36, L640: "the SRS this design succeeds" → "the SRS this design supersedes" (or "replaces"). As written it parses as "this design succeeds [at something]".

### N-03 — Anthropomorphic cost framing
L32: "work that was already paid for"; L503: "work that was already paid for." → "work already performed". Also L692: "gives the replay audit record a place to live" → "stores the replay audit record".

### N-04 — "well trodden" / idiom in a technical comparison
L527: "the Celery default transport is well trodden" → "the Celery default transport is widely deployed".

### N-05 — Subjective reading claim
L562–563: "the guard reads as the obvious expression of 'my lease is still valid'." → "the guard states the intended invariant directly."

### N-06 — Redundant contrast
L438: "so degradation is visible instead of silent" → "so degradation is visible". L348: "This is the expected path, not an error" → "This is the expected path."

### N-07 — Decorative adverbs
L505: "fails the first two goals directly" → "fails the first two goals".
L417: "a job that legitimately needs more than fifteen minutes" → "a job that needs more than fifteen minutes".
L554: "is not a candidate at all" → "is not a candidate".
L555: "loses the retry deterministically" → "loses the retry".

### N-08 — Muddled comparative at the timing budget
L400: "One ordering matters more than the absolute values:" → "The relative ordering matters; the absolute values are secondary."

### N-09 — Anthropomorphic / decorative framing in Timing budget
L413–414: "which makes a long parse and a recovery race each other by design" → "which makes a long parse and lease recovery contend for the same window."

### N-10 — Undefined referent and comma splice in Alternative C rejection
L535–537: "This flips if Redis is already operated, the team will not run a second broker, and a recovery delay equal to the visibility window is acceptable." → "The decision reverses when three conditions hold: Redis is already operated, the team will not run a second broker, and a recovery delay equal to the visibility window is acceptable."

### N-11 — Unverifiable claim about the SRS
L331: "the one state the SRS forbids: a row with no message" → "the state the SRS forbids: a row with no message" (or cite the SRS requirement id). L396: "they are the mechanism that produced the stuck-`retrying` state" → "they produce the stuck-`retrying` state described in The Problem."

### N-12 — Dangling comparative and causal filler
L261–263: "The prior values live here, which is why the reset no longer destroys the history the SRS asks for." → "The prior values live here, so the reset preserves the history the SRS requires." ("no longer" has no antecedent state in this document.)

### N-13 — Sentences carrying two claims where they can be split
L43: "Storing attempts on the file row erases that history on replay and makes 'how many attempts did this file take' unanswerable." → split into two sentences.
L45: "Three consequences follow, and they set the scope of this design:" → "Three consequences define the scope of this design:". L367–369 (list item 7): split "delete chunks / insert new set / mark done" into three clauses with explicit ordering. L485: "It also adds a write every interval per running job" → "It also adds one lease-renewal write per running job per renewal interval (interval undefined; see Open questions)."

---

## Summary
| Severity | Count |
|:--|:--|
| 🔴 Blocker | 4 |
| 🟡 Major | 14 |
| 🟢 Nit | 13 |
| **Total** | **31** |

## Three most damaging prose defects

1. **B-01** — The job/attempt object model contradicts itself across L41–42, L196, L211 and L219. Every downstream mechanism (claim, fencing, replay, `attempts`) inherits the ambiguity; a naive implementer cannot build the table.
2. **B-02** — "stays `retrying` forever" (L382) is refuted by the reconciler guarantee at L325–327. The absolute is the sole support for rejecting the SRS retry mechanism, so the rejection argument collapses on its own text.
3. **B-03** — The Problem section's only cost figure ("takes minutes to parse", L31) is later disowned as unmeasured (L610). A document that asserts then retracts its own premise loses the reader's trust in every unmarked number that follows.
