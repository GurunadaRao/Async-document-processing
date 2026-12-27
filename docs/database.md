# Database

PostgreSQL 17 with pgvector. The source of truth is SQL:

- [db/schema.sql](db/schema.sql): tables, constraints and indexes, marked by milestone.
- [db/queries.sql](db/queries.sql): reference statements for the application's queries. SQLAlchemy
  may express them differently; the conditions must match. 7b and 8a queries are not written yet.

## Tables

```mermaid
erDiagram
    cases ||--|{ case_reports : "has"
    cases ||--o{ case_ratings : "rated by"
    cases ||--o| case_disputes : "disputed once"
    cases ||--o{ notifications : "announced by"
    cases ||--o{ case_events : "history"
    documents ||--o{ case_events : "history"
    documents ||--o{ chunks : "split into"
    documents ||--o| documents : "replaces"
```

| Table | One row is |
|:--|:--|
| `cases` | one issue |
| `case_reports` | one citizen's submission to it |
| `report_embeddings` | a report's meaning, for finding duplicates |
| `case_ratings` | one reporter's rating |
| `case_disputes` | the reason a resolution was disputed |
| `notifications` | one message to one user; the push queue too |
| `device_tokens` | one browser that accepts push |
| `totp_secrets` | an authenticator app, its secret encrypted |
| `totp_sessions` | which sign-ins have entered a code |
| `staff` | a staff member's role, mirrored from Firebase to route notifications |
| `case_events` | one change, never edited; also role changes |
| `documents`, `chunks` | an upload (its file is in object storage), its searchable pieces |
| `job_runs` | last success of a scheduled job |
| `precedents` | an officer's note on a fix, and its embedding |
| `triage_runs` | the triage queue, and what the model said about a case |

## Rules the database enforces

- A status fits its type; a resolved case has a resolution and a time.
- One dispute per case; one rating per reporter per case; one submission per idempotency key.
- One queued, processing or ready copy of a file.
- Events cannot be updated or deleted.

The application enforces who may act (`policy.py`), which transition is allowed (conditional
updates) and the hourly limit (a per-user advisory lock).

## Conventions

- `timestamptz` everywhere, in UTC. UUID keys for anything in a URL.
- `text` with check constraints, not database enum types, so values change with a plain migration.
- One transaction per use case; the event is written in the same transaction as the change.
- Keyset pagination, not offsets.
- Bound parameters only.
- Each Alembic migration has a tested downgrade.

## Deferred

- Vector index: search is exact until measurements say otherwise.
- Keeping and deleting citizen data is an open question. `case_events` refuses deletion, so the
  answer must say how personal data is removed: event details must never contain it.
