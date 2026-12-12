# Critic Report — Stage 7

**Target:** `docs/designs/asynchronous-document-processing.md`
**Scope:** lines 1–693 (feature range)
**Standards:** `docs/reviews/standards/feature-spec-standard.md`
**Reviewers:** design, structural, style (run independently, same range)
**Raw findings:** 22 (Stage 5) + 18 (Stage 6) + 31 (style) + 30 (structural) + 36 (design) = 137, consolidated below to 45 (10 blockers, 27 major, 8 nits).

---

## Verdict

The document is candid about its trade-offs and its alternatives section is not decorative. It fails on three substantive counts, and they are the same three an implementer will hit on day one:

1. **The fencing story is only half-applied.** The epoch guard protects the `jobs` row and nothing else. Chunk writes are keyed on `document_id`, so a worker whose lease expired can silently replace a completed document's chunks.
2. **The recovery model has two dead ends.** A `retrying` row keeps a live lease, so its republished message can never be claimed; a `processing` row killed at the hard limit matches no selector at all.
3. **The retrieval contract is undecidable.** 200 ms P95 and a 5 s reranker are stated as one contract in Goals and as a conflict in NFR, and the conflict is then recorded as an open question.

The structural failure underneath all three: the document argues for per-attempt rows, specifies attempt state on the job row, and never resolves which it means. Most other findings are consequences of that unresolved decision or of the document being 40% implementation plan by weight.

---

## Consolidated findings

### 🔴 Blockers

| ID | Finding | Sources |
|:--|:--|:--|
| C-01 | **Chunk writes are unfenced.** Step 7 deletes and re-inserts chunks by `document_id`; `chunks` has no `job_id` or `lease_epoch`. A zombie worker overwrites a completed document's chunks, and the terminal guard then fails only the status update — the transaction still commits the chunk set. Contradicts the statement that a stale worker cannot overwrite a newer result. | DS B1 |
| C-02 | **Retry and replay never clear `lease_expires_at`.** The claim refuses a row with a live lease, so a 20 s backoff becomes a 15-minute stall and CUJ 3 is false. Found independently by three reviewers. | ZO1, CR3, DS B2 |
| C-03 | **No recovery path for expired `processing` rows.** `dispatch_pending` selects `queued`/`retrying`; `expire_exhausted` requires `attempts >= max_attempts`. A worker killed at the 10-minute hard limit leaves a row no selector matches. CUJ 2 describes this scenario and credits the reconciler, which has no such step. | CR2, DS B3 |
| C-04 | **Job/attempt model contradicts itself.** "One job is one attempt" and "one row per attempt" coexist with `attempts = attempts + 1` on that row and replay resetting it. Alternative B is rejected for exactly the model the schema implements. | ZO3, CR1, ST B-01, SR B1 |
| C-05 | **No API contract in the feature range.** `status_url`, `stage`, `chunk_count`, `sources`, the replay 202 body, the 409, and the duplicate-upload status code exist only in CUJ prose and the implementation plan. | SR B3, ST M-03, CR13 |
| C-06 | **Component inventory contradicts itself and the reconciler has no settled identity.** "Four runnable processes" over a list of three plus "Stores"; "two stores" vs "three data stores"; reconciler described as a leader-elected loop **or** a beat task **and** as a separate process from beat; compose lists no reconciler service. Recovery correctness rests on this component. | ZO7, CR11, CR12, SR B2, ST M-04, DS M2, DS N1 |
| C-07 | **The RabbitMQ rationale is not supported by the design's own mechanics.** Redelivery is consumed and acked while the lease is live, so the broker does not shorten the recovery bound; the lease does. Quorum-durability claims require a 3-node cluster the deployment never specifies. | ZO2, DS B5 |
| C-08 | **Retrieval latency is two incompatible contracts.** Goals allow "reranking either inside that budget or explicitly excluded"; NFR says 200 ms cannot contain a cross-encoder; Open Questions calls the SRS ambiguous. FR-RET-01 scopes 200 ms to retrieval and FR-RET-02 gives reranking 5 s, so the ambiguity is manufactured rather than inherited. | ZO4, DS B4, DS M9, SR M5, ST M-06, ST M-07 |
| C-09 | **"BM25" is not implementable as specified.** A `tsvector` plus GIN index cannot produce BM25 scores; Postgres offers `ts_rank_cd` at best. AC-06 depends on this ranking. | CR10, DS B4 (ranking clause) |
| C-10 | **Tenant scope and prompt injection are both deferred to prose.** `/v1/query` is specified for a trusted network with one shared token, and retrieved document text is injected into the LLM context with no trust boundary. Citation validation prevents invented chunk ids, not injected instructions. | ZO12, DS B6, SR M14 |

### 🟡 Major

| ID | Finding | Sources |
|:--|:--|:--|
| C-11 | Metrics emitted in worker memory never reach the only scrape target (`api:8000/metrics`); no multiprocess mode, Pushgateway, or worker endpoint. `queue_depth` has no defined source or owner. | CR6, ZO11, DS N7 |
| C-12 | `progress`, `stage`, and `correlation_id` are in the contract with no writer in any described flow; `correlation_id` also sits on `jobs` though the SRS puts it on `documents`. | CR5, ZO8, ST M-09, DS N9 |
| C-13 | Concurrent identical uploads have no defined conflict path, and the loser leaves an unreferenced S3 object with no cleanup. | CR9, DS M4 |
| C-14 | `file_hash UNIQUE` plus "return the existing job" means a permanently failed document can never be re-uploaded into clean work. | DS M20 |
| C-15 | Admin replay: same credential as uploads, no rate limit, no `WHERE status='failed'` guard, and it leaves `finished_at`, `last_error`, `error_class`, `chunk_count`, `stage`, `progress` stale. | ZO9, DS M13, SR M19 |
| C-16 | Reconciler has no interval, batch size, overlap protection, or HA, and `jobs` has none of the three indexes its selectors need. `reconcile_lag_seconds` has no threshold. An alert is detection, not mitigation. | DS M2, DS M3 |
| C-17 | The dispatch selector omits `next_retry_at`, so backoff is ignored in SQL; the 2-minute staleness marker can consume the whole 120 s P95 target; recovery republish has no jitter or rate limit. | DS M3, ZO15 |
| C-18 | Per-class retry budgets ("once on the heavy queue", "higher-memory route") exist in the error table but not in `attempts`/`max_attempts`, and no heavy queue is declared. `MemoryError` is not reliably raised under an OOM kill. | CR8, DS M5, ST M-08, ZO19 |
| C-19 | Five arguments are restated three or four times each (lease heartbeat, embedding split, embedding migration, reranker budget, DLQ-as-state), inflating length and letting the statements drift apart. | SR M2, SR M3, SR M4, SR M5, SR M6, ZO16 |
| C-20 | No canonical state list or transition table; the five `status` values are never enumerated in the document that defines their CHECK constraint, and `stage` duplicates the terminal value `done`. | SR M12, SR M11, CR4, SR N8 |
| C-21 | No requirements traceability matrix. NFR-REL-04, NFR-SEC-04, NFR-MAINT-03, FR-ING-01, FR-OBS-04 and AC-08 have no design treatment and no divergence entry. | DS M16, SR M9, SR M13, ZO10, ZO13 |
| C-22 | No capacity model: no upload rate, query QPS, corpus growth, or hardware. Every "adequate" and "at any realistic volume" claim is unfalsifiable. | DS M1, ST M-11, ST M-12, DS N3, ZO22 |
| C-23 | No lifecycle: retention, deletion/erasure API, backup cadence, RPO/RTO, or restore ordering, despite an acknowledged single-primary risk. | DS M11 |
| C-24 | Parser attack surface is unbounded inside the 100 MB limit (ZIP inflation, parser CVEs, no sandbox or resource caps), and the parser choice is a named component with no evaluation. | DS M12, SR M17 |
| C-25 | Per-attempt temp directory leaks on every kill, with no sweeper, quota, or free-space pre-flight. | DS M19 |
| C-26 | Query embedding has no owner, budget, timeout, or fallback, yet sits inside the 200 ms box in the diagram. | DS M8 |
| C-27 | HNSW is left at defaults with no `m`, `ef_search`, recall target, or RAM figure, and the `document_ids` filter's effect on ANN recall is unaddressed. | DS M6, DS M7 |
| C-28 | Chunk idempotence is specified twice and incompatibly (delete-then-insert vs `ON CONFLICT DO UPDATE`); delete also makes `chunk_id` unstable across retries, so citations dangle. | ST B-04, DS M18 |
| C-29 | Security posture is documented non-compliance: `/metrics` exception, NFR-SEC-04 (SSE) dropped without a divergence, no TLS/secret/credential story. | DS M15, ZO10 |
| C-30 | Hashing and staging of a 100 MB upload sit inside the 500 ms P99 with no streaming design or measurement. | DS M14 |
| C-31 | Front matter is under-specified (team as author, no version or classification) and `Status: Draft` contradicts a settled divergences table and a committed implementation plan. | SR M15 |
| C-32 | No phased slice: a documentation-only repository becomes a full production stack in one pass, with no vertical slice or measurement gate before scale work. | ZO14 |
| C-33 | Goals mix SLOs with an architecture rule, and restate numbers that NFR owns. | SR M16, ZO21 |
| C-34 | Alternatives: the Postgres `SKIP LOCKED` queue is never evaluated although the document already runs a polling reconciler; rejections of C and D are asserted rather than evidenced. | ZO5, DS M17 |
| C-35 | Terminology drift: no glossary, `job_id`/`job id`/`job identifier`, bare "epoch" for `lease_epoch`, `error` vs `last_error`, and "attempt" redefined without saying so. | SR M10, ST M-01 |
| C-36 | Ordering: Additional Resources is placed before Future Improvements and Divergences, decisions sit at H3 inside the architecture section, and DLQ semantics are filed under Observability. | SR M8, SR M1, SR M6 |
| C-37 | Contract field ambiguity: `status_url` is undefined, "SRS body plus `status_url`" adds nothing, the replay response is unspecified, and error codes appear only in the plan. | CR13, SR M19, ST M-03 |

### 🟢 Nits

| ID | Finding | Sources |
|:--|:--|:--|
| C-38 | "A 50-page PDF takes minutes to parse" is asserted as fact and disowned as unmeasured 580 lines later. | ST B-03 |
| C-39 | "The row stays `retrying` forever" is an inaccurate absolute: it describes the rejected countdown path, where nothing republishes. Reword, do not re-architect. | ST B-02 (downgraded, see adjudications) |
| C-40 | Unbacked absolutes and decorative adverbs: "at any realistic volume", "cannot collide", "adequate", "immediately", "legitimately", "deterministically". | ST M-05, ST M-11, ST M-12, ST M-13, ST N-07, DS N3 |
| C-41 | "Prometheus cannot present a bearer token" is factually wrong; scrape config supports `authorization`. The real constraint is static credential handling. | ST M-02, DS M15 |
| C-42 | Schema gaps: `error_class`/`progress` have no CHECK or range, `VECTOR(1536)` is hardcoded against a configurable model, `tsv` generation and language unstated, chunk overlap magnitude missing. | DS N5, DS N6, CR15, ST M-10 |
| C-43 | Formatting: table delimiter styles differ, CUJ headings are Title Case while the rest are sentence case, bullet punctuation varies, references lack URLs and versions, no TOC. | SR N1, SR N3, SR N4, SR N7, SR N9, SR N6 |
| C-44 | `documents_processed_total` counts terminal transitions, so replay double-counts a document. | DS N4 |
| C-45 | Result artifacts are uploaded before the DB commit with no compensation, and 404/413/timeout semantics for `GET /v1/jobs/{id}` and `POST /v1/query` are unspecified. | DS N10, CR9 |

---

## Adjudications (findings not accepted as written)

| Finding | Ruling | Reason |
|:--|:--|:--|
| ST B-02 — "stays `retrying` forever" refutes the reconciler guarantee | **Downgraded to nit (C-39)** | In place, the sentence describes the rejected Celery-countdown path, which has no reconciler. The prose is imprecise, not self-contradictory. Replacement wording should say "no component republishes it". |
| CR12 — "two stores" vs "three data stores" | **Absorbed into C-06** | Real, but it is one instance of the inventory contradiction, not a separate nit. |
| DS B6 — tenant scoping as a blocker | **Partially accepted** | The tenant gap is already a recorded decision and a stated prerequisite; re-litigating it is out of scope here. The **prompt-injection** half is accepted as new and blocking for the endpoint (C-10). |
| DS B4 / ZO4 — "the document manufactures the reranker ambiguity" | **Accepted, with a caveat** | The SRS does scope 200 ms to retrieval and 5 s to reranking. The design should resolve it by reading its own baseline; whether 200 ms is achievable for retrieval-only remains unvalidated and is not resolved by this ruling. |
| CR10 — "BM25" | **Accepted** | Confirmed: `tsv` plus GIN cannot score BM25. Either name an extension or rename the mechanism and the affected acceptance criterion. |

---

## Traceability matrix

| Source | Finding ids | Consolidated to |
|:--|:--|:--|
| Stage 5 (zoom-out, 22) | 1, 2, 3, 4 | C-02, C-07, C-04, C-08 |
| | 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 | C-34, C-19, C-06, C-12, C-15, C-21/C-29, C-11, C-10, C-21, C-32, C-17 |
| | 16–22 | C-19, C-32, C-24, C-18, C-20, C-33, C-22 |
| Stage 6 (comprehension, 18) | 1, 2, 3 | C-04, C-03, C-02 |
| | 4, 5, 6, 7, 8, 9 | C-20, C-12, C-11, C-26/C-29, C-18, C-13 |
| | 10, 11, 12, 13, 14, 15, 16, 17, 18 | C-09, C-06, C-06, C-05/C-37, C-21, C-42, C-09, C-42, C-30 |
| Style (31) | B-01, B-03, B-04, B-02 | C-04, C-38, C-28, C-39 |
| | M-01 … M-14 | C-35, C-41, C-37, C-06, C-40, C-08, C-08, C-18, C-12, C-42, C-22, C-40, C-40, C-45 |
| | N-01 … N-13 | C-40, C-35, C-40, C-40, C-40, C-40, C-40, C-40, C-40, C-40, C-21, C-35, C-19 |
| Structural (30) | B1, B2, B3 | C-04, C-06, C-05 |
| | M1 … M19 | C-36, C-19, C-19, C-19, C-08, C-36, C-23 (risk section), C-36, C-21, C-35, C-20/C-42, C-20, C-21, C-10, C-31, C-33, C-24, C-04 (problem split), C-37 |
| | N1 … N9 | C-43, C-43, C-43, C-43, C-06, C-43, C-43, C-20, C-43 |
| Design (36) | B1, B2, B3, B4, B5, B6 | C-01, C-02, C-03, C-08, C-07, C-10 |
| | M1 … M20 | C-22, C-06/C-16, C-17, C-13, C-18, C-27, C-27, C-26, C-08, C-18, C-23, C-24, C-15, C-30, C-29, C-21, C-34, C-28, C-25, C-14 |
| | N1 … N10 | C-06, C-22, C-22, C-44, C-42, C-42, C-11, C-33, C-12, C-45 |

Every raw finding maps to at least one consolidated item. No finding was dropped without an adjudication row.

---

## Recommended repair order

1. **Decide the entity model (C-04)**, then apply it to the claim, replay, and CUJ text. Six other findings dissolve or shrink once this is settled.
2. **Close the two recovery dead ends (C-02, C-03)** and add the lease-clearing statement plus the `expire_leases` step. This is the smallest edit with the largest correctness gain.
3. **Fence chunk writes (C-01)** and pick one chunk idempotence mechanism (C-28).
4. **Add the API section (C-05)** and the state table (C-20).
5. **Settle the retrieval contract (C-08)** and name the keyword mechanism (C-09).
6. Fix the inventory (C-06), the RabbitMQ statement (C-07), and the reconciler specification (C-16).
7. Only then do the traceability matrix (C-21), capacity model (C-22), and the duplication/ordering cleanup (C-19, C-36).
