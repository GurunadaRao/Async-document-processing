# Structural Review — `asynchronous-document-processing.md` (lines 1–693)

Standard applied: `docs/reviews/standards/feature-spec-standard.md`. Scope: line 1 to line 693 (stops before `## Detailed Implementation Plan`). Heading hierarchy in scope is syntactically valid (no skipped levels, all H2s under one H1); every finding below is content-placement, ordering, duplication, or contract-format.

Counts: 🔴 3 · 🟡 18 · 🟢 9

## 🔴 Blockers

**B1. Job/attempt entity model self-contradicts (L195-197, L211, L219-220, L273, L144-147).**
`A file and an attempt are separate rows. One document is uploaded once; one job is one attempt to process it. Retries and replay create new attempts, not new documents.` (L195-197) and `**jobs** holds execution state, one row per attempt` (L211) establish attempt = row. The table then puts `attempts INT | incremented on claim` and `max_attempts` on that same row (L219-220) and the claim increments it in place (L273 `attempts = attempts + 1`). CUJ 6 replay keeps the same job (`the job is queued, attempts is reset`, L144-146). Therefore a job row accumulates many attempts, which is the exact model Alternative B is rejected for (L515-521). No attempt table, `attempt_id`, or attempt history exists. Edit: delete "one row per attempt" claims (L211, L196) and rename the counter (`retry_count`) with a new attempts-history table, or add the attempts table the prose promises. As written, the architecture section's first table violates its own preamble.

**B2. Component and store counts disagree across four locations (L25-26, L153, L155-163, L633; diagram L165-191).**
- L25-26: "It shows the four runnable components, the **two stores**".
- L153: "Four runnable processes share **three data stores**."
- L155-163: four bullets = API, Worker, Reconciler, **Stores** — i.e. three processes plus one grouped store bullet, so "four runnable processes" is not what the list contains.
- L159: Reconciler is "a single leader-elected loop, **or** a Celery beat task" — one component with two possible runtimes.
- L633: "The reconciler and beat are **two more processes**" — asserts they are separate.
- L165-191: the ASCII flow shows PostgreSQL, RabbitMQ and S3, i.e. three stores, contradicting L25.
Edit: pick one inventory (3 processes + 3 stores, or 4 services incl. beat), fix L25 and L153, split the `Stores` bullet out of the process list, and resolve beat as either the reconciler's runtime or a fourth service.

**B3. Feature range has no API contract despite promising one (L91-96, L125-127, L132-137, L142-147).**
CUJ 1 promises `job_id`, `document_id`, `status_url` (L92-93) plus `stage`/`chunk_count` in status (L95); CUJ 5 promises `sources` and a fixed empty-retrieval string (L134-137); CUJ 6 promises 202 and 409 (L144-147). There is no `## Interface` / `## API` H2 anywhere in 1-693, no request/response schema, and no error-code table (`UNSUPPORTED_FILE_TYPE`, `FILE_TOO_LARGE` first appear at L842-844, outside scope). CUJ 4 (duplicate upload) never states a status code at all (L125-127). The contract exists only at L736-743 in the implementation plan. Edit: insert an API section before `## Technical Plan`, or move L736-743 up; add the duplicate-upload response code to CUJ 4.

## 🟡 Major

**M1. `### Decisions taken in this section` has no definable scope (L461-480).**
It is an H3 inside `## Technical Plan (Architecture)`, but "this section" is ambiguous: the decisions reference dispatch (L313), fencing (L265), the worker pipeline (L351) and retrieval/embedding, i.e. every prior H3. It also restates material held in `## Divergences from the SRS` (L666-692) and `## Future Improvements` (L651-664). Edit: promote to `## Design Decisions` at H2, place before `## Alternatives Considered`, and reference divergence rows by number instead of repeating them.

**M2. Lease-renewal decision duplicated three times plus a divergence row (L416-418, L484-486, L653-654, L677).**
L416-418 states it is out of scope and "recorded as an open question"; L484-486 restates it as an open question with cost/benefit; L653-654 restates it as a future improvement with the same cost/benefit; L677 records the timing divergence. Three of these say the same thing. Edit: keep one canonical statement in Future Improvements, one-line pointer from L416.

**M3. Embedding-split decision duplicated (L467-469, L657-658, L680).**
L467-469 and L657-658 both give the identical trigger "embedding time exceeding one third of total job time" and identical cost "a second claim protocol"; L680 repeats the decision in the divergence table. Edit: keep the trigger in one place, cross-reference.

**M4. Embedding-model migration duplicated (L487-489, L655-656).**
Both bullets describe `embed_model` visibility plus missing dual-read/shadow-index plan. Edit: collapse to one, in Open Questions (it is unresolved, not a future improvement with a trigger).

**M5. Reranker/200 ms conflict repeated four times with no single owner statement (L66-67, L437-438, L490-493, L606-609).**
Goals hedge it (L66-67), retrieval restates the 5 s budget (L437-438), Open Questions calls the SRS "ambiguous" (L490-493), Performance repeats the conflict verbatim (L606-609). The document therefore presents a Goal that its own NFR section declares unmeetable, in two different sections. Edit: pick one section (Risks) to hold the unresolved conflict; remove it from Goals or rewrite the Goal as conditional.

**M6. DLQ-as-state discussion is filed under `### Observability` (L457-459).**
A storage/semantics decision ("the dead-letter queue is a state, not a queue") is not an observability concern; it is then repeated as a decision (L470-471) and as divergence #12 (L684). Move to Data model or Decisions.

**M7. No `Risks & Mitigations` section; risk bullets state risks without mitigations (L583-587, L618-620, L621-624, L631-634).**
The standard's "Risks & Limits" clause requires failure modes plus how they will be mitigated. `## Non-Functional Requirements` opens by limiting itself to "only the items that carry risk" (L585) but then lists accepted costs: L620 "This is the accepted cost of one transactional store", L623-624 "The Redis to RabbitMQ change has no message-level rollback", L631-634 gives sizing/deployment burden with no mitigation. Only L627 supplies a mitigation ("an alert on it is required"). Edit: add a `## Risks & Mitigations` H2 with a table (Risk | Impact | Mitigation | Owner) and move L591-634 bullets into it.

**M8. Back-matter precedes a substantive section; decision rationale fragmented (L636-692).**
`## Additional Resources` (L638) is separated by a thematic break (L636) as if the document ends, then `## Future Improvements` (L651) and `## Divergences from the SRS` (L666) follow. Divergences is core rationale (16 rows of design-vs-SRS differences) sitting after a references appendix. Edit: order as Divergences → Decisions → Alternatives → Future Improvements → Additional Resources, or move Divergences adjacent to Alternatives.

**M9. Requirement IDs are orphaned; no traceability table (L595, L598, L649, L686).**
`NFR-SEC-01`, `NFR-SEC-02`, `FR-OBS-02`, `FR-OBS-03` are cited with no definition, no SRS section pointer and no mapping table. L585-587 says the SRS target table is the source for numbers but never says where in the SRS. L649 goes further and refers to "the span attributes named in FR-OBS-02" while the Observability section (L449-456) never maps to those attributes. Edit: add a Requirements Traceability table (ID | SRS location | How this design satisfies/diverges) and expand each ID at first use.

**M10. No glossary; terminology and casing drift (L37, L57, L320, L784; L195-197 vs L219).**
The SRS defines a glossary (`docs/srs.md` L30-41: Document, Job, Worker, Claim, Lease). The design introduces `lease_epoch`, `stage`, `error_class`, `dispatched_at`, `reconciler`, and a redefined "attempt" with no definitions. Casing is inconsistent for the same concept: "job identifier" (L37, L57), "job id" (L320, L784), `job_id` (code). "epoch" is used bare at L268, L295, L353, L465 where `lease_epoch` is meant. Edit: add `## Terminology` after Overview, adopt one form (`job_id`) in prose, and define attempt vs job explicitly.

**M11. Data-model tables break their own format (L201-259).**
- Type is packed into the name cell (`| \`id\` UUID |`) while the header says `Column | Notes` — there is no Type column.
- L230 crams three columns into one row: `| \`created_at\`, \`started_at\`, \`finished_at\` | |`.
- Eight rows have an empty Notes cell and therefore undocumented nullability/defaults: L209, L222, L225, L226, L230, L239, L240, L259.
- `status` is given the non-enumerating note "five states, CHECK constraint" (L217), while `stage` enumerates all values (L218).
Edit: add a `Type`/`Null` column, one column per row, enumerate the five status values, or drop the Notes column where it carries nothing.

**M12. No canonical state machine or transition table (L217, L265-311, L85-147).**
Five states are never listed in one place; transitions must be reverse-engineered from the claim SQL (L270-286), the exhaustion SQL (L305-311), CUJ prose (L94-95, L116-118) and the error table (L386-392). A spec that promises "keep every state transition in one service class" (L68-69) and defines a CHECK constraint (L217) must enumerate states and legal transitions. Edit: add a state table or transition diagram in `### Data model`.

**M13. Acceptance criteria are referenced later but never introduced (SRS `AC-01`..`AC-08`; design L998, L1105, L1116, L1123-1125).**
The feature range has no AC mapping; the implementation plan binds tests to AC-01/03/04/05/06/08. A fresh reader of 1-693 cannot resolve any AC ID. Edit: add an `## Acceptance Criteria` or traceability subsection mapping each CUJ/Goal to AC IDs before the implementation plan.

**M14. Blocking prerequisite filed as a Non-Goal, and duplicated in three sections (L77-80, L443, L591-594, L687).**
L77-80 lists tenant scoping under `## Non-Goals` while simultaneously calling it "a blocking prerequisite, not a feature"; L593-594 says it is "recorded in Non-Goals for the same reason", duplicating instead of cross-referencing; L687 repeats it. A Non-Goal means out of scope; a blocking prerequisite means in-scope gate. This is a category error that changes what "done" means. Edit: move to a `## Prerequisites` / Risks entry and leave one sentence in Non-Goals.

**M15. Front matter is under-specified and status contradicts content (L3-5, L668, L694).**
`Author: V-MAX engineering` (team, not owner), `Status: Draft`, no Document Version, no Classification, no reviewers/approvers, no change log — while repo precedent (`docs/srs.md` L4-7) carries Version, Date, Status and Classification. `Status: Draft` also sits above "Settled during drafting" (L668) and a fully committed 200+ line implementation plan (L694+). Edit: adopt the SRS metadata block, name an owning individual, add Version/Classification, and set status to match maturity (e.g. "For Review, v1.0").

**M16. `## Goals` mixes SLOs with an implementation constraint; numbers duplicate NFR Performance (L57-69, L604-614).**
L68-69 "Keep every state transition in one service class" is an architecture rule, not a goal, and is unverifiable. The 500 ms / 120 s / 200 ms numbers are restated at L606-613 without a pointer. Edit: move L68-69 to Decisions; make Goals a table (Goal | Metric | Target | Verified by) and delete the restatement in Performance.

**M17. Parser choice is a named, unevaluated component (L74-75, L647; no corresponding section).**
Non-Goals defers to "MinerU or Docling" as black boxes; Additional Resources lists both. No section selects one, states the interface, or evaluates them as an alternative — a gap against the standard's Alternatives Rule for a component the architecture depends on ("Parse to Markdown and metadata", L363). Edit: add an "Alternative G: parser selection" or a one-paragraph decision with the interface boundary.

**M18. `## The Problem` merges product problem and SRS-schema critique (L30-34 vs L36-43).**
Two distinct problems (blocking request; SRS schema cannot represent attempts) share one H2 with no subdivision, and the second half is really divergence #2 (L674). Edit: split into `### Product problem` / `### Specification gap`, or move L36-43 to Divergences and leave a one-line pointer.

**M19. Field naming drift `error` vs `last_error`; replay response body undefined (L226, L258, L146, L740).**
The schema and audit log use `last_error`; the response model uses `error`. The feature range never states what the replay 202 returns or what the status 200 body contains, although CUJ 1 promises fields (L92-95). Edit: define one name per concept and add the response shapes to the new API section (see B3).

## 🟢 Nits

**N1. Table delimiter styles differ within the same document (L202, L214, L235, L252, L387 vs L672).** Data-model and error tables use `|:---|:---|`; Divergences uses `|:--|:--|:--|`. Normalise.

**N2. Thematic breaks are used twice and inconsistently (L7, L636).** L7 closes the metadata block; L636 closes the NFR block before Additional Resources, making the appendix look like a document boundary. Pick one convention (both or neither).

**N3. Heading capitalisation is inconsistent (L87-139 vs L193, L445).** CUJ H3s use Title Case ("Upload a document and watch it finish"); all other H3s use sentence case ("Data model", "Observability"). Normalise to sentence case.

**N4. Heading names deviate from the standard's canonical names (L28, L149).** "The Problem" vs `Problem Statement`; "Technical Plan (Architecture)" vs `Proposed Architecture`. Renaming makes the spec checkable against the template.

**N5. Architecture is represented twice and can drift (L23-26 vs L165-191).** The SVG is declared authoritative with an editable source; the inline ASCII diagram is a second rendering that already disagrees on store count (B2). Add a note that the ASCII is illustrative, or remove it.

**N6. No TOC and no section numbering; cross-references are by name (L383 "Alternative D", L443 "see Non-Goals").** Name-based refs break silently on rename. Add numbered headings or anchors.

**N7. Bullet punctuation is inconsistent across sections.** Goals bullets end with periods (L57-69); Decisions bullets do not (L463-480); NFR bullets end with periods (L591-602). Standardise per section.

**N8. `stage` includes the value `done`, which duplicates terminal status `done` (L218 vs L217, L95).** Two fields sharing a terminal value invites inconsistent reads. Drop `done` from the stage vocabulary.

**N9. External references carry no URLs or versions (L641-649).** "PostgreSQL `pgvector` HNSW index documentation", "Celery documentation", "RabbitMQ quorum queue documentation" — unresolvable without a search, and the index parameters claimed in L641-642 are never named. Add links/pins, or state the version.

## Standard coverage map (lines 1-693)

| Standard requirement | Present | Location / gap |
|:--|:--|:--|
| Problem Statement | Partial | L28 — merged with spec critique (M18) |
| Goals & Non-Goals | Yes | L55, L71 — one category error (M16, M14) |
| Proposed Architecture | Yes | L149 — counts contradiction (B2), no state table (M12) |
| Alternatives Considered | Yes | L495 — 6 alternatives with Pros/Cons/Reason; parser absent (M17) |
| Risks & Mitigations | Partial | L583 — risks without mitigations, no titled section (M7) |
| Alternatives Rule | Pass | L497-581 each carry explicit rejection rationale |
| Risks & Limits | Partial | security/scale present (L589-634); failure modes for exhausted/OOM only in L386-392 table; no mitigation column |
