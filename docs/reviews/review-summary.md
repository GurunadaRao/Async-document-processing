# Review Record — Asynchronous Document Processing and Retrieval Service

**Target:** `docs/designs/asynchronous-document-processing.md` (1,157 lines)
**Protocol:** EGM Goldfish Review, interactive mode, all rubrics
**Completed:** 2026-12-10
**Outcome:** Review concluded with findings open. The document is not approved for
implementation as written.

---

## Stages

| Stage | Review | Report | 🔴 | 🟡 | 🟢 |
|:--|:--|:--|:--|:--|:--|
| 5 | Zoom-out (architecture altitude) | `zoom_out_report.md` | 4 | 11 | 7 |
| 6 | Comprehension (naive reader) | `comprehension_report.md` | 2 | 9 | 7 |
| 7 | Critic (design, structural, style) | `critic_report.md` | 10 | 27 | 8 |
| 8 | Intermediate zoom-out (convergence) | `intermediate_zoom_out_report.md` | 3 | 6 | 1 |
| 9 | Implementation readiness | `implementation_readiness_report.md` | 10 | 23 | 8 |

Stage 7 consolidated 137 raw findings into 45, mapping every raw id to a
consolidated item and adjudicating five that were not accepted as written.
Stage 9 consolidated 72 raw findings into 41. Counts are per stage and overlap;
they are not additive.

---

## Open blockers

Deduplicated across stages. Each row must be closed before implementation starts.

| # | Defect | Source stages |
|:--|:--|:--|
| 1 | **Job/attempt entity model is undecided.** "One job is one attempt" and "one row per attempt" coexist with `attempts = attempts + 1` on one row. Alternative B is rejected for the model the schema implements. | 5, 6, 7, 9 |
| 2 | **Retry and replay never clear `lease_expires_at`.** The claim refuses a row with a live lease, so a 20 s backoff becomes a 15-minute stall and CUJ 3 is false. No SQL for `fail`, `schedule_retry`, or `replay` exists in the plan. | 5, 6, 7, 9 |
| 3 | **No reclaim path for an expired `processing` row.** `dispatch_pending` covers `queued`/`retrying`; `expire_exhausted` requires `attempts >= max_attempts`. A worker killed at the 10-minute hard limit leaves a row no selector matches. | 6, 7, 9 |
| 4 | **Replay resets `lease_epoch`** (plan L869–870) where CUJ 6 requires increment (L145). A replayed job re-uses the first attempt's fencing token, so a zombie from that attempt passes the guard. | 9 |
| 5 | **Chunk writes are unfenced.** The persist step deletes and re-inserts by `document_id`; `chunks` has no `job_id` or `lease_epoch`, and the epoch guard covers only the `jobs` update. Chunk idempotence is also specified twice, incompatibly (delete-then-insert vs `ON CONFLICT DO UPDATE`). | 7, 9 |
| 6 | **No API contract in the feature range.** `status_url`, `stage`, `chunk_count`, `sources`, the replay 202 body, the 409, and the duplicate-upload status code exist only in CUJ prose and the implementation plan. | 7, 9 |
| 7 | **Component inventory contradicts itself** across L25, L153, L155–163, L633 and the diagram; the reconciler is "a loop **or** a beat task" and simultaneously a separate process from beat. Recovery correctness rests on it. | 5, 6, 7, 9 |
| 8 | **The RabbitMQ rationale is not supported by the design's own mechanics.** Redelivery is consumed and acked while the lease is live, so the broker does not shorten the recovery bound; the lease does. Quorum durability requires a 3-node cluster the deployment never specifies. | 5, 7 |
| 9 | **Retrieval latency is two incompatible contracts.** Goals allow reranking "inside that budget or explicitly excluded"; NFR says 200 ms cannot contain a cross-encoder. FR-RET-01 scopes 200 ms to retrieval and FR-RET-02 gives reranking 5 s, so the ambiguity is manufactured rather than inherited. | 5, 7, 9 |
| 10 | **"BM25" is not implementable as specified.** A `tsvector` plus GIN index cannot produce BM25 scores; Postgres offers `ts_rank_cd` at best. AC-06 depends on this ranking. | 6, 7, 9 |
| 11 | **Tenant scope and prompt injection are both deferred to prose.** `/v1/query` ships on a trusted network with one shared token, and document text enters the LLM context with no trust boundary. | 5, 7 |
| 12 | **Deployment artefacts are prose, and no step applies the migration.** `alembic.ini`, `env.py`, and `0001_initial.py` are created and never run; the reconciler has no deployed identity. | 9 |
| 13 | **Worker and beat metrics are never scraped.** No multiprocess mode, Pushgateway, or worker endpoint; every later drill asserts an unobservable value. | 6, 7, 9 |
| 14 | **Celery configuration is incomplete.** No queue binding, routing, beat schedule, or batch limits, so the heavy/retry routes named in the error table cannot exist. | 9 |
| 15 | **No exception-to-`error_class` classifier, and retry-write failure behaviour is unspecified.** | 9 |
| 16 | **The test suite certifies the design with blockers 2 and 5 still broken.** The crash test cannot fail on chunk corruption; the retry test asserts a transition no code path performs. | 9 |
| 17 | **No capacity model, no traceability matrix, no phases or buildable checkpoints.** Every "adequate" claim is unfalsifiable and no phase leaves the codebase buildable. | 7, 9 |

---

## Adjudications

Five Stage 7 findings were not accepted as written; they are recorded with
reasons in `critic_report.md` under "Adjudications". The two that matter:

- "The row stays `retrying` forever" was downgraded to a nit. In place, it
  describes the rejected Celery-countdown path, which has no reconciler. The
  prose is imprecise, not self-contradictory.
- Tenant scoping as a blocker was partially declined: it is already a recorded
  decision and a stated prerequisite. The prompt-injection half was accepted as
  new and blocking (blocker 11).

---

## Root causes

Stage 8 reduced the findings to two:

1. **No canonical execution model.** No single statement of what a job is, which
   states exist, who owns each field, and which writes are fenced. Reclaim, lease,
   chunk, replay, and idempotence defects are one missing table read several ways.
2. **Component names standing in for proofs.** "RabbitMQ gives durability," "the
   reconciler gives recovery," "the lease gives safety," "the trusted network gives
   isolation" name components without showing invariants end to end.

---

## Correction to the record

The document is 1,157 lines. An earlier figure of 939 was wrong and was carried
into the Stage 7 and Stage 8 dispatches. It did not affect any review range: all
feature-range reviews stopped at line 693, where `## Detailed Implementation Plan`
begins. The implementation plan is L694–1157.

---

## Next action

The single decision that unblocks the most: declare PostgreSQL the authoritative
execution ledger, define correctness against an explicit state machine with fenced
side effects, and treat the broker as an optional wake-up hint rather than the
recovery authority. Blockers 1, 2, 3, 4, 5, 7, 8, and 13 become mechanically
checkable once that decision is written down. This is the owner's decision, not
the review's.
