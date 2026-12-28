# Design

Architecture: how it is built. Behaviour is in [spec.md](spec.md). Parts not yet built are planned.
Data: [database.md](database.md). Routes: [api.md](api.md).
Entities and lifecycles: [entities.md](entities.md).

## 1. Stack and structure

Next.js frontend; FastAPI backend; Firebase Auth; PostgreSQL with pgvector (milestone 2);
SQLAlchemy async, asyncpg and Alembic. One API process, one ingestion worker, one scheduled
command. Firebase Cloud Messaging for push. Google Gemini (free tier) for AI. Files are in object storage
through the S3 API. No message broker, search engine or graph store. The worker ingests documents, triages cases and sends
pushes.

```mermaid
flowchart LR
    B[Browser] --> N[Next.js]
    N -->|/v1 rewrite| A[FastAPI]
    A --> F[Firebase Auth]
    A --> P[(PostgreSQL + pgvector)]
    W[Ingestion worker] --> P
    E[Escalation command] --> P
    B -->|signed PUT and GET| S[(Object storage)]
    A --> S
    W --> S
    W --> M[Gemini]
    A --> M
    W --> C[FCM]
    C --> B
```

The browser calls `/v1/*` on the Next.js server, which rewrites to `API_URL` (default
`http://127.0.0.1:8000`). Treat `API_URL` as a build-time setting.

`frontend/src/proxy.ts` sets a content security policy on every page, with a new script nonce each
time, so pages are rendered per request. The browser may reach the site itself, Google sign-in and
messaging, and file storage. Set `STORAGE_ORIGIN` (read at run time, default
`http://127.0.0.1:9000`) to the storage endpoint's origin, or uploads and photos are blocked.
`npm run start` against the Auth emulator also needs
`AUTH_EMULATOR_ORIGIN=http://127.0.0.1:9099`; `npm run dev` allows that address by itself.

Browser push: the Notifications page asks for permission, `public/sw.js` shows the message, and
signing out removes the browser's token.

### Layers

Dependencies point inward. Milestone 2 moves the current modules into this shape.

```
backend/app/
  api/        routes, request and response models, error mapping
  services/   one module per use case; owns the transaction
  domain/     pure rules: policy, lifecycle, deadlines, types; no I/O, no framework
  adapters/   repositories (SQL), firebase, parser, embedder, llm
  main.py     builds the adapters and hands them to the services
  worker.py, escalate.py, set_role.py    other entry points using the same services
backend/tests/
frontend/src/
  app/        pages
  lib/        API client, auth session
  components/ shared UI
```

| Layer | May import | Never |
|:--|:--|:--|
| `api` | services, domain | SQL, provider SDKs |
| `services` | domain, adapter interfaces | FastAPI types |
| `domain` | standard library | anything else |
| `adapters` | domain, libraries | api, services |

## 2. Core flows

Submit:

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API route
    participant S as SubmitCase service
    participant D as PostgreSQL
    B->>A: POST /v1/cases + token + Idempotency-Key
    A->>A: verify token, validate body
    A->>S: submit(user, report)
    S->>D: BEGIN, lock reporter
    S->>D: same key seen? count last hour
    S->>D: insert case, report, event
    S->>D: COMMIT
    S-->>B: 201 citizen view
```

Every action: verify token, load the case, `policy.can`, conditional update, write the event,
commit. A refused view is 404, a refused action 403, a lost race 409.

Ingestion:

```mermaid
stateDiagram-v2
    [*] --> queued: upload
    queued --> processing: worker claims
    processing --> ready: chunks saved in the same transaction
    processing --> queued: attempt failed
    processing --> failed: third attempt
    failed --> queued: admin retries
    queued --> retired
    ready --> retired: admin or replacement
    failed --> retired
    processing --> retired
```

Notifications: the change and its `notifications` rows commit together; the worker then sends
them through FCM, retrying up to 3 times and deleting tokens FCM rejects. A user with no device,
or at least one successful send, counts as pushed. The message is data only, for the browser's service
worker to show; the worker sends only when Firebase credentials are set. A user keeps 10 devices at
most. Pushing and ingestion run as separate tasks, so
a large document cannot delay a push. The browser needs a
service worker, permission and HTTPS (localhost excepted); iPhones receive push only for a site
added to the Home Screen.

Retrieval: embed the question, search `ready` chunks, return passages with their source. With an
LLM (7a) the passages also ground a draft, which an officer must approve.

## 3. Design principles

| Principle | What it means here |
|:--|:--|
| Single responsibility | a route translates HTTP; a service runs one use case; a repository holds SQL |
| Open for extension | a new parser or embedding provider is a new adapter; services do not change |
| Substitutable | every adapter, fake ones included, passes the same contract tests |
| Small interfaces | `Embedder.embed(texts)`, `Parser.parse(bytes)`; no catch-all "AI client" |
| Depend on abstractions | services declare `typing.Protocol` interfaces; `main.py` supplies them |

Also: keep it small; add an interface only where there is a real second implementation (a test
fake counts) or an outside system; validate at the edges; fail closed; make retries safe.

## 4. Patterns

| Pattern | Where | Why |
|:--|:--|:--|
| Ports and adapters | Firebase, embedder, parser, LLM, clock | test without the outside world |
| Repository | cases, documents | SQL in one place |
| Service per use case, one transaction | `services/` | clear boundary for commit and event |
| Policy object | `domain/policy.py` | one answer to "may they?" |
| State machine as conditional updates | lifecycle, ingestion | no lost updates, no locks held by users |
| Idempotency key | submit | a double click makes one case |
| Queue in the database (`SKIP LOCKED`, lease) | worker | no broker |
| Audit events | `case_events` | who did what |
| Separate response models | citizen, staff | private fields cannot leak by omission |

Not used, on purpose: microservices, event sourcing, CQRS, a generic repository base class, a
dependency injection container.

## 5. Practices

- Types checked (mypy, TypeScript); ruff and ESLint in CI.
- Tests: domain rules with no I/O; services with fake adapters; repositories and migrations against
  real PostgreSQL; a few end-to-end runs per milestone.
- Structured logs with a request id; never tokens, descriptions or emails.
- Time comes from an injected clock, so deadlines and escalation are testable.
- Settings are validated at startup.

## 6. Identity and access

- The API verifies the Firebase ID token with a revocation check and requires a verified email.
- That ID token is the caller's JWT (RS256, signed by Google). The API issues no token of its own
  and holds no signing key. It arrives as a bearer header, never a cookie, so there is no CSRF
  surface.
- Checks, in order: size limit; signature, issuer, audience and expiry (10 s clock allowance);
  revocation and disabled account; per-user rate limit (`AUTH_RATE_LIMIT_PER_MINUTE`, default 120);
  sign-in provider is Google or email and password; verified email; second factor where the role needs it.
- The rate limit counts verified users only and lives in memory (one API process). Invalid tokens
  are not counted.
- `POST /v1/auth/logout` revokes the caller's sessions on every device.
- Every response is `no-store` with security headers and a server-made `X-Request-ID`; an
  unexpected error returns no detail. API docs are off unless `API_DOCS_ENABLED=true`.
- `services/authentication.py` holds the use case behind a `TokenVerifier` protocol, the rules are
  in `domain/session.py`, and `main.create_app` wires the Firebase adapter in.
- 401 is only for a bad, expired or revoked token. Server faults (credentials, network) are 503.
- The Auth emulator is allowed only when `AUTH_EMULATOR_ENABLED=true` and the project id starts
  with `demo-`. `/v1/auth/config` then gives the browser the emulator address. Otherwise the API refuses to start if `FIREBASE_AUTH_EMULATOR_HOST` is set.
  Emulator tokens are unsigned.
- Roles and department are custom claims, set by `python -m app.set_role`. No admin HTTP token.
- Email and password accounts are for demonstration and are made by `python -m app.demo_logins`,
  which marks them verified. There is no sign-up screen. An account made directly through
  Firebase has an unverified email and is refused.
- `policy.py` is the only place roles are compared. It lists the allowed roles for every action,
  ends in a deny, and provides `case_scope(user)` for list queries.
- Every request by an `admin`, `dept_head` or `commissioner` requires the TOTP second factor.
  Admin writes also require a sign-in less than 1 hour old.
- The codes are V-MAX's own (RFC 6238), not Firebase's, which needs a paid-tier upgrade. A
  Firebase `sign_in_second_factor == "totp"` claim is still accepted. Otherwise the API looks for a
  code entered for this sign-in: the pair (uid, `auth_time`), good for 12 hours.
- Secrets are stored encrypted (AES-GCM, `TOTP_ENCRYPTION_KEY`, bound to the uid). A code works
  once; five wrong codes wait 15 minutes; only a sign-in under 1 hour old can set an app up, and a
  confirmed one is never replaced.
- `set_role` refuses those three roles for an account with no authenticator app, so users enrol
  first, on the Authenticator app page. It shows the setup key and an `otpauth://` link, not a QR
  code (no extra library).
- A lost device is reset by a server command (not yet written; until then, delete the account's
  `totp_secrets` row).
- For staff the browser uses session persistence and signs out after 30 idle minutes. This is a
  browser control; the API does not enforce it.
- `set_role` writes a `role_changed` event (actor `cli:<server user>`; detail: target uid, role,
  department) and the `staff` row, then sets the claim and revokes tokens, then commits. If the
  event cannot be written the role is not changed. A failed commit after the claim is fixed by
  running the command again, which is safe.
- A case the user may not view returns 404. An action refused on a case they may view returns 403.
  A wrong status returns 409.

## 7. Ingestion and retrieval

### Direct upload

1. The browser asks the API for an upload address, giving the size (and a photo's type). The API
   checks the policy and the limit and signs a `PUT` to `staging/{hash of uid}/{upload id}`, good for
   10 minutes, with the length signed into it.
2. The browser sends the file to storage. It never passes through the API or Next.js.
3. The browser finishes: `POST /admin/documents` for a document, or the case submission for a
   photo. The API reads the staged file, checks it, and writes the checked bytes under a new key
   (`documents/…`, `photos/…`) that no upload address was ever signed for. The staged copy is
   deleted; the bucket removes abandoned ones after a day.

The staging key holds the uploader's identity, so one user cannot finish another's upload. A photo
is decoded and saved again as a JPEG, which drops all metadata. The original is never shown. Photos
are read through addresses signed for 5 minutes, only by those who may read that report. A retired
document keeps its file. Without a configured bucket these routes answer 503 and the rest works.

### Documents

- States: `queued`, `processing`, `ready`, `failed`, `retired`.
- The worker claims a row with `FOR UPDATE SKIP LOCKED`, increments `attempts` and takes a
  15 minute lease. Expired leases are reclaimed. After 3 attempts the document is `failed`.
- Chunks are inserted and the document marked `ready` in one transaction, only if it is still
  `processing` with the same attempt number. So a stale worker or a retired document changes nothing.
- `sha256` is unique among documents that are not failed or retired.
- Files are checked by signature, not name, and limited in pages and decompressed size. Parsing
  (`pypdf`, `python-docx`) runs in a subprocess with a time limit, a memory limit where the OS
  supports it (the Linux container), and no secrets or network. No extracted text means `failed`.
- Chunks: about 800 tokens with 100 overlap. Search: exact vector search over `ready` documents,
  top 5. Add keyword or approximate indexes only if test questions show a need.
- An upload may name `replaces_id`, which must be a `ready` document (otherwise 409). The old
  document stays live until the new one is `ready`, and is retired in that same transaction.
- The preview returns chunk text in order with page numbers.
- A failed attempt waits 5 minutes per attempt made. A provider 429 does not use an attempt and
  waits 15 minutes. The lease is renewed between embedding batches.
- Retrying a failed file that was uploaded again is 409 `duplicate_document`.
- Tests use a fake embedder.

## 8. AI provider and safety

Gemini with `GEMINI_API_KEY`: `gemini-embedding-2` at 768 dimensions for passages and queries, and
`gemini-3.5-flash` for classification and drafts (`GEMINI_DRAFT_MODEL` picks another), both behind
adapters. This embedding model takes the task as a text
prefix (`task: search result | query: …`, `title: … | text: …`). `AI_ENABLED=false` switches both
off. Free-tier input may be used by Google and read by reviewers, so only public documents and
made-up complaints are used with it. Phone numbers and emails are removed from any case text
before it is sent. Request limits are shown in Google AI Studio; a 429 is
retried later and never blocks a case.

Document and complaint text is data, never instructions. The model gets no tools. Its output is
validated against fixed values, and set a spending limit with the provider before enabling it.

### Drafts

The draft step takes the 5 nearest live passages, drops any farther than cosine distance 0.42
(`evaluation/grade.py`). If search found passages but none is near enough, the model chooses
`search` with other words or `give_up`; code allows one more search, redacts the new words, and
always drafts from the citizen's own text. Then it asks the draft model for
`{answerable, answer, sources}` as JSON. `domain/` accepts the reply only if every source is one of
the passages sent and the answer is 1 to 4000 characters. Otherwise, or when no passage is near enough (the model is then not asked),
there is no draft. It is saved only while the case is unresolved and the claim current, with a
`drafted` event by `system`. Citations keep a copy of each passage.

Triage is a graph, in plain Python: `domain/triage_graph.py` holds the shared state and the edges,
`classify -> retrieve -> grade -> draft -> verify`, with `rewrite` leading back to `retrieve` once.
`services/triage_case.py` runs one node at a time and logs the path taken. `verify` asks the model
whether the cited passages support every statement; anything but a plain yes drops the draft. A
case now costs up to four model calls. Approving a question whose draft
cites a document that is no longer live needs `sources_rechecked: true`, else 409 `stale_draft`; the
cited rows are locked for the approval.

### Precedents

A confirmed note is saved `queued` with the case row locked and still resolved. The worker embeds it
as one passage with the document lease and retry rules and marks it `ready`, only while the claim is
current. Passage search is the nearest of live chunks and `ready` precedents together, so drafts and
officers see both, and a draft's citation says which it is. A dispute retires the note in its own
transaction; a draft citing a retired one is stale.

### Duplicates

Before the submit transaction, the redacted description is embedded (task `sentence similarity`)
with a 3 second limit. No transaction is open while the provider answers. In the transaction, a lock
on the type and department makes two similar reports sent together become one case. `domain/` picks
the closest unresolved case within 250 m (or the same ward) whose first report has cosine similarity
of at least 0.91, and the case row is locked and rechecked before the report joins it. The cut-off
comes from `python -m evaluation.duplicates`: on 28 made-up pairs the closest pair of different
problems scored 0.899. Every embedded report is stored; a report made while AI was off is never
matched. A split locks the case, needs 2 or more reports, and moves one to a new case.

### Triage agent

The agent is a fixed sequence run by `services/triage_case.py`, not a model choosing its own steps.
Submitting or splitting writes a `triage_runs` row in the same transaction; a joined report does not.
The worker claims it for an unresolved case, with the lease and retry rules of ingestion (a busy
provider is retried after 2 minutes) and works on the redacted first report:

1. Classify: the model returns `{department, routine, urgency, reason}`. A reply with any value
   outside those allowed is discarded whole.
2. Apply, in one transaction with the case row locked: priority from severity (problems only), then
   the department of an `Unassigned` case. Anything a person has changed is left. The model gets no
   tools and writes nothing; changes are the same conditional updates and events as a person's,
   actor `system`. The classification is saved, so a later attempt does not ask again.
3. Draft, for a question or a routine problem, as below.

Severity and the at-risk rule (spec section 5) are pure functions in `domain/`. Lists and the
escalation command use the same at-risk function.

## 9. Scheduling

`python -m app.escalate` runs every 5 minutes from the host's scheduler (by hand on a laptop). It updates a case only
from the previous level, so repeated or overlapping runs are harmless, and records its last
successful run.

With `RUN_JOBS_IN_API=true` the API process runs the worker and this escalation itself (`app/jobs.py`),
for a host with no free worker or scheduler. Both stop while such a host sleeps: an escalation then
happens when the next request wakes it, not on time. A host that stays up should run them apart.

## 10. Decisions

| Decision | Reason |
|:--|:--|
| The API lists each user's screens (`policy.sections`) | the website never compares roles; hiding a link is not the protection |
| Tailwind, framer-motion and lucide for the sidebar layout (owner) | a shadcn-style component; `clsx` and `tailwind-merge` come with it |
| Own authenticator codes, not Identity Platform (owner) | the upgrade asked for a payment card |
| Script nonces from a Next.js proxy, at the cost of rendering each page per request | a fixed policy cannot allow Next's inline scripts without allowing injected ones too |
| Triage has its own queue table, written with the case | submitting never waits on AI; a case submitted while AI is off is triaged later |
| `gemini-3.5-flash`, not 3.8, classifies and drafts (owner) | 3.8 kept answering "busy" on the free tier |
| Triage may lower a priority but not push a deadline later | an automatic change only ever shortens a deadline |
| A draft needs at least one source among the passages sent, and none outside them | an uncited answer cannot be checked by the officer |
| A stale draft is approved only with an explicit recheck, whatever text is sent | the server cannot tell an edited draft from a new answer |
| Drafting drops passages beyond cosine distance 0.42; the officer's passage list is not cut | search always returns the nearest, however far. Measured answers reached 0.40 and unanswerable questions started at 0.31, so only the clearly unrelated is dropped |
| Triage may search twice, in plain Python: the model chooses between fixed actions and code bounds the loop | a citizen's words often differ from a procedure's; a graph library would add a dependency for one loop |
| Triage is an explicit graph with a `verify` node, without a graph library (owner: graph engineering) | every path is in one place and testable without a database; a citation proves a passage was sent, not that it says what the draft says |
| One municipality, no tenant id | smaller first version |
| PostgreSQL for all records; files in object storage, uploaded with signed addresses (owner) | files do not pass through the app or grow the database. Replaces "PostgreSQL only" |
| The S3 API, not one provider's SDK | the provider can be chosen or changed by settings |
| Upload length is signed, and checked again when the upload is finished | a `PUT` address is the one form every S3 provider supports |
| Ingestion state lives on the document row | no broker or job table |
| Roles assigned by a server command | no admin token to leak |
| Gemini free tier for embeddings and drafts (owner: free cloud AI) | no cost; see section 8 for the data rule |
| Website plus FCM push, no email or SMS (owner) | free, and the database stays the record |
| Dispute once within 7 days; "Not sure" goes to the commissioner (owner) | officers cannot close a case unchallenged; no misfiled cases by guesswork |
| Google sign-in, plus email and password for demonstration accounts (owner) | reviewers can try each role without a Google account; no sign-up screen or password reset. Passwords are the weakest way in, so remove these accounts before real use |
| TOTP for `admin`, `dept_head`, `commissioner` (owner) | these accounts see or change the most |
| `admin` is separate from case roles | uploading rules and handling cases are different jobs |
| Junior officers are limited to their department | same rule for all non-commissioner officers |
| Firebase ID token as the only JWT | a second token would add a signing secret and a second revocation path |
| Revocation check on every authenticated request | one rule, at the cost of a Firebase lookup |
| Browser reaches the API through a rewrite | one origin, no CORS |
| Ports and adapters with a pure domain layer | testable without Firebase or a provider |
| The browser can use the Auth emulator, by the same guard as the API | screens can be tried without real accounts or keys |
| Local database address is `127.0.0.1`, not `localhost` | on Windows `localhost` tries IPv6 first and each new connection waits |
| `VMAX_DATABASE_URL`, local port 5433 | an old `.env` names a remote server in `DATABASE_URL`; port 5432 was in use |
| The app may use a Neon database instead of the local one, set in `VMAX_DATABASE_URL` (owner) | the local container is not always running; CI and the default stay local; tests need their own database, which they empty |
| Triage, clustering, escalation and precedents are all required (owner) | the project abstract promises them |
| Officers approve AI text before a citizen sees it (owner) | a wrong AI answer must not reach a citizen as official |
| The agent is a fixed pipeline without tools | predictable, testable, and complaint text cannot steer it into actions |
| At-risk prediction is a fixed rule (owner) | no real history to train a model on |
| Precedents are separate officer-written notes (owner) | past fixes are reused without citizen text entering the pool |
| Duplicates are matched during submission, with a time limit | no merged-case state and no tracking ID that changes later |
| Merge cut-off 0.91, above the measured 0.899 of different problems | a wrong merge hides a problem; a missed one only costs a second case |
| A report stores its own ward | a split case needs the place its reporter gave |
| At risk, overdue and severity are worked out, not stored | nothing to keep in step |
| A precedent has its own table, not a `documents` row | it has no file, and one passage |
| An overloaded or unreachable provider counts as a rate limit | the document is not at fault, so no attempt is used |
| Officers ask for passages with a button; the question is the first report, redacted | no AI call, and no text sent, unless someone wants it |
| The parser child gets an empty environment and blocked sockets; its memory limit is Linux only | the block is inside Python, not an OS sandbox; a real one needs a container |
| Light theme by default with a dark switch kept in a cookie; system fonts; colours only as tokens (`frontend/DESIGN.md`) | no flash, nothing downloaded, nothing the security policy blocks |
| The API may run the worker and escalation itself, off by default | the free host has no worker or scheduler; no new service and no copy of the secrets |
