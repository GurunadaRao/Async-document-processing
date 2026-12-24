# Design

How it is built. Behaviour is in [spec.md](spec.md). Parts not yet built are planned.

## 1. Stack

Next.js frontend; FastAPI backend; Firebase Auth; PostgreSQL with pgvector (milestone 2);
SQLAlchemy async, asyncpg and Alembic. One API process, one ingestion worker, one scheduled
command. No message broker, search engine, graph store or object store.

```
backend/app/      main, config, firebase, auth, policy, set_role, api/
backend/tests/
frontend/src/     app/ (pages), lib/
```

The browser calls `/v1/*` on the Next.js server, which rewrites to `API_URL` (default
`http://127.0.0.1:8000`). Treat `API_URL` as a build-time setting.

## 2. Identity and access

- The API verifies the Firebase ID token with a revocation check and requires a verified email.
- 401 is only for a bad, expired or revoked token. Server faults (credentials, network) are 503.
- The Auth emulator is allowed only when `AUTH_EMULATOR_ENABLED=true` and the project id starts
  with `demo-`. Otherwise the API refuses to start if `FIREBASE_AUTH_EMULATOR_HOST` is set.
  Emulator tokens are unsigned.
- Roles and department are custom claims, set by `python -m app.set_role`. No admin HTTP token.
- `policy.py` is the only place roles are compared. It lists the allowed roles for every action,
  ends in a deny, and provides `case_scope(user)` for list queries.
- Admin routes also require the TOTP second factor and a sign-in less than 1 hour old for writes.
  The expected claim is `firebase.sign_in_second_factor == "totp"`; confirm it on a real token.
- `set_role admin` refuses an account with no enrolled TOTP factor, so users enrol first. A lost
  device is reset by a server command.
- A case the user may not view returns 404. An action refused on a case they may view returns 403.
  A wrong status returns 409.

## 3. Data

| Table | Main columns |
|:--|:--|
| `cases` | id, tracking_id (unique), type, department, priority, status, ward, deadline, escalation_level, resolution, created_at |
| `case_reports` | id, case_id, reporter_uid, description, latitude, longitude, photo, rating, comment, created_at |
| `case_events` | id, case_id or document_id, actor_uid, action, detail, created_at (append only) |
| `documents` | id, filename, sha256, size, content, status, attempts, lease_expires_at, error, replaces_id, uploaded_by |
| `chunks` | id, document_id, position, page, text, embedding, embedding_model |

Cases have no title. Officer lists show the first 80 characters of the first report's description;
a citizen's list shows their own.

Every status change is a conditional update (`... WHERE id = :id AND status = :expected`) that
writes its event in the same transaction.

## 4. API

| Route | Who |
|:--|:--|
| `POST /v1/cases`, `GET /v1/cases`, `GET /v1/cases/{id}` | signed in; lists use `case_scope` |
| `POST /v1/cases/{id}/start`, `/resolve`, `/approve`, `/priority`, `/reassign`, `/rating` | per `policy.py` |
| `GET /v1/cases/{id}/passages` | officer assistant |
| `POST`, `GET /v1/admin/documents`, `GET /v1/admin/documents/{id}` (text preview), `POST /v1/admin/documents/{id}/retire`, `/retry` | admin |

Citizens and officers get different response models.

## 5. Ingestion and retrieval

- States: `queued`, `processing`, `ready`, `failed`, `retired`.
- The worker claims a row with `FOR UPDATE SKIP LOCKED`, increments `attempts` and takes a
  15 minute lease. Expired leases are reclaimed. After 3 attempts the document is `failed`.
- Chunks are inserted and the document marked `ready` in one transaction, only if it is still
  `processing` with the same attempt number. So a stale worker or a retired document changes nothing.
- `sha256` is unique among documents that are not failed or retired.
- Files are checked by signature, not name, and limited in pages and decompressed size. Parsing
  (`pypdf`, `python-docx`) runs in a subprocess with time and memory limits and no secrets or
  network. No extracted text means `failed`.
- Chunks: about 800 tokens with 100 overlap. Search: exact vector search over `ready` documents,
  top 5. Add keyword or approximate indexes only if test questions show a need.
- An upload may name `replaces_id`, which must be a `ready` document (otherwise 409). The old
  document stays live until the new one is `ready`, and is retired in that same transaction.
- The preview returns chunk text in order with page numbers.
- Tests use a fake embedder.

## 6. AI safety

Document and complaint text is data, never instructions. The model gets no tools. Its output is
validated against fixed values, and set a spending limit with the provider before enabling it.

## 7. Scheduling

`python -m app.escalate` runs every 5 minutes from the host's scheduler. It updates a case only
from the previous level, so repeated or overlapping runs are harmless, and records its last
successful run.

## 8. Decisions

| Decision | Reason |
|:--|:--|
| One municipality, no tenant id | smaller first version |
| PostgreSQL only, including uploaded files | fewer services; move files out if size demands it |
| Ingestion state lives on the document row | no broker or job table |
| Roles assigned by a server command | no admin token to leak |
| `admin` is separate from case roles | uploading rules and handling cases are different jobs |
| Junior officers are limited to their department | same rule for all non-commissioner officers |
| Revocation check on every authenticated request | one rule, at the cost of a Firebase lookup |
| Browser reaches the API through a rewrite | one origin, no CORS |
