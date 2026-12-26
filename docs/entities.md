# Entities, lifecycles and state

The business objects of V-MAX, who owns each, and how each one changes. Behaviour is in
[spec.md](spec.md); tables are in [database.md](database.md). **Planned** marks what is not built.

## 1. Systems

Five areas of one backend and one database, not separate services.

| System | Owns | Answers |
|:--|:--|:--|
| Identity | accounts, staff | who is this, and what may they do? |
| Cases | case, report, rating, dispute, case event | what was reported, and where does it stand? |
| Intelligence (planned) | triage run, report embedding | what does it mean, and how urgent is it? |
| Knowledge (planned) | document, chunk, precedent | what do we know that helps answer it? |
| Follow-up (planned) | notification, device token, job run | who must be told, and what is late? |

## 2. Entities

| Entity | What it is | Stored in | State |
|:--|:--|:--|:--|
| Account | a signed-in person | Firebase, not our database | managed by Firebase |
| Staff member | a role and department, for routing messages | `staff` | exists or not |
| Case | one issue; the unit of work | `cases` | section 4.1 |
| Report | one citizen's submission to a case | `case_reports` | never edited |
| Rating | one reporter's score of the outcome | `case_ratings` | cleared by a dispute |
| Dispute | the one challenge to a resolution | `case_disputes` | never edited |
| Case event | one change, and who made it | `case_events` | append only |
| Triage run (planned) | the agent's work on one case | `triage_runs` (new) | section 4.2 |
| Report embedding (planned) | a report's meaning, for finding duplicates | `report_embeddings` (new) | written once |
| Document (planned) | an official file | `documents`, `document_files` | section 4.3 |
| Chunk (planned) | a searchable passage of a document | `chunks` | lives with its document |
| Precedent (planned) | an officer's general note on a fix | `precedents` (new) | section 4.4 |
| Notification (planned) | one message to one user | `notifications` | section 4.5 |
| Device token (planned) | one browser that accepts push | `device_tokens` | deleted when rejected |
| Job run (planned) | when a scheduled job last succeeded | `job_runs` | overwritten |

The department list is fixed in code, so it is not an entity. The draft and its citations are part
of the case.

### New entities

**Triage run.** At most one per case: state, attempts, lease, suggested department, route (routine
or site visit), urgency, reasons, model and finish time. Severity is not stored; it is worked out
from urgency (medium if unknown) and the number of distinct reporters.

**Draft job.** One per question: state, attempts and lease. Triage takes it over in 7c.

**Report embedding.** One per report: the vector and the model that made it.

**Precedent.** Case, department, note, embedding, who confirmed it, and state. A case has at most
one that is not retired. The note is short enough to be one passage, so it needs no chunks.

**Citation** (inside a case's draft). Source kind (document or precedent), source id, page, and a
copy of the passage text, so the draft still shows what it relied on after the source is retired.

## 3. Relationships

```mermaid
erDiagram
    ACCOUNT ||--o{ REPORT : submits
    ACCOUNT ||--o| STAFF : "may be"
    CASE ||--|{ REPORT : groups
    CASE ||--o{ RATING : receives
    CASE ||--o| DISPUTE : "may have"
    CASE ||--o{ CASE_EVENT : records
    CASE ||--o| TRIAGE_RUN : "analysed by"
    CASE ||--o{ PRECEDENT : "teaches"
    CASE ||--o{ NOTIFICATION : announces
    REPORT ||--o| REPORT_EMBEDDING : "compared by"
    DOCUMENT ||--o{ CHUNK : "split into"
    DOCUMENT ||--o| DOCUMENT : replaces
    ACCOUNT ||--o{ DEVICE_TOKEN : owns
```

A citizen has no tie to a case except a report on it.

## 4. Lifecycles

### 4.1 Case

Problem:

```mermaid
stateDiagram-v2
    [*] --> open: submitted
    open --> in_progress: start
    open --> resolved: resolve
    in_progress --> resolved: resolve
    resolved --> open: dispute, once, within 7 days
```

Question:

```mermaid
stateDiagram-v2
    [*] --> pending_approval: submitted
    pending_approval --> resolved: approve, edit or write the answer
```

A case is never closed or deleted. `resolved` is final once the dispute window passes.

Changes that keep the status:

| Change | Allowed while | Effect |
|:--|:--|:--|
| Change priority | unresolved problem | new deadline from the start of the clock |
| Reassign | unresolved | new department; deadline kept |
| Join a report (planned) | unresolved | one more reporter; may raise priority |
| Split a report (planned) | unresolved, 2 or more reports | the report moves to a new case |
| Escalate (planned) | unresolved problem | level 0 to 1 to 2, never skipping or repeating |
| Rate | resolved | one per reporter |

A dispute also sets escalation level 1, restarts the clock, clears ratings and retires the case's
precedent.

A split case starts like a new one, with its clock starting when its report was made.

These are worked out when read, never stored:

| Flag | True when |
|:--|:--|
| overdue | unresolved and the deadline has passed |
| at risk (planned) | the rule in spec section 5 |
| disputable | resolved problem, never disputed, within 7 days |

### 4.2 Triage run (planned)

```mermaid
stateDiagram-v2
    [*] --> queued: written with the case
    queued --> processing: worker claims
    processing --> done: result applied
    processing --> queued: attempt failed
    processing --> failed: third attempt
    queued --> skipped: case already resolved
    processing --> skipped: case resolved meanwhile
```

The result is applied in one transaction with the case row locked. A priority or department that a
person has set (seen in the case's events) is left alone. With AI off, runs stay `queued`. A failed
run is not retried; officers work the case by hand.

### 4.3 Document (planned)

```mermaid
stateDiagram-v2
    [*] --> queued: upload
    queued --> processing: worker claims
    processing --> ready: all passages saved
    processing --> queued: attempt failed
    processing --> failed: third attempt
    failed --> queued: admin retries
    queued --> retired
    processing --> retired
    ready --> retired: admin or replacement
    failed --> retired
```

Only `ready` is searched. `retired` is final.

### 4.4 Precedent (planned)

The same states, rules and worker as a document. Saving a confirmed note creates it as `queued`. A
dispute or an admin retires it. Editing means retiring it and writing another.

### 4.5 Notification (planned)

Two independent facts, not one status:

- **Read:** `read_at` is empty until the user reads it.
- **Push:** waiting, then pushed, or given up after 3 attempts. The website list keeps it either way.

## 5. How state changes

1. **One service per change, one transaction.** The change, its event and its notifications commit
   together or not at all.
2. **Conditional updates.** The update names the state it expects. If someone else got there first
   it changes nothing and the caller gets 409.
3. **The server decides.** Responses to staff list `allowed_actions`; the browser shows those and
   reloads after each action. It holds no state of its own about a case.
4. **Queues live in the database.** A worker claims a row with a lease; an expired lease is
   reclaimed, and a stale worker's result is refused.
5. **AI proposes, code applies.** Model output is checked against fixed values before any change.
6. **Repeats are safe.** Submission has an idempotency key; escalation moves only from the previous
   level.

## 6. Still to settle

| Item | When |
|:--|:--|
| How similar two reports must be to merge | measured in milestone 7b |
| SQL for the three new tables | when their milestone is designed |
| Routes for split, triage results and precedents | same |
| How long citizen data is kept, and how it is removed | before real citizens |
