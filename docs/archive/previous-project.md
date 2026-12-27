# V-MAX: project context for the fresh build

> **Historical. Nothing here is a requirement.** It describes a removed system. Current documents: `docs/spec.md`, `docs/design.md`, `docs/plan.md`. The old commit is `d193081`.

Written 2026-12-24. The previous working tree is gone and is not being recovered.
This records what is known about it, as a reference for the rebuild.

**Sources**
- **[session]**: the old code and notes as read on 2026-12-24, before the files were removed. It cannot be re-checked.
- **[git]**: commit `d193081` ("Initial commit"), still readable with `git show d193081:<path>`.
- **[audit]**: findings from the authentication and authorisation audit, read from code, not exploited.

## 1. Product

V-MAX (P1): agentic RAG-driven citizen grievance redressal for a municipality. The portal was branded NagarSetu. [session]

- Citizens report problems or ask questions, with photo and location.
- Duplicate reports are clustered by distance and meaning.
- Each case is triaged, given a priority and an SLA deadline, and escalated if late.
- Officers get guidance from municipal SOPs and past verified fixes.
- It sits on an asynchronous document ingestion and retrieval (RAG) core.

## 2. Flow

1. **Intake and dedupe.** Active cases in the same tenant are compared (latest 50): within 250 m if both have coordinates, otherwise same ward, then a semantic match. A match adds a report to the case. From 5 reports, a `problem` case gains one priority level.
2. **Triage.** An LLM returns `triage_path`, `title`, `department`, `priority`, with a rule-based fallback.
   - `question`: AI drafts an answer from city rules; status `pending_approval` until a junior officer approves or edits it.
   - `problem`: status `open` with an SLA deadline.
3. **Officer work.** SOP playbook plus similar past fixes; resolve with note and photo.
4. **Escalation.** Level 1 (Department Head) within 60 min of the deadline; level 2 (Commissioner) 60 min after it. Run by a scheduled task.
5. **Close.** All reporters are notified, the fix is saved as resolution memory, citizens rate 1 to 5.

| Priority | SLA |
|:--|:--|
| critical | 4 h |
| high | 12 h |
| medium | 48 h |
| low | 72 h |

Statuses seen: `open`, `in_progress`, `pending_approval`, `resolved`. Tracking ID: `CMP-YYYYMMDD-XXXXXX`.

## 3. Stack

| Area | Choice |
|:--|:--|
| Language | Python 3.12, `uv` with committed lockfile |
| API | FastAPI, Pydantic v2, pydantic-settings |
| Database | PostgreSQL + pgvector, SQLAlchemy async, Alembic |
| Queue | Celery + Beat, RabbitMQ quorum queues |
| Object storage | S3 / MinIO (documents) |
| Images | Cloudinary, server-signed uploads |
| Identity and realtime | Firebase Auth, Firestore |
| Retrieval | pgvector + keyword, optional Elasticsearch and Neo4j, RRF, rerank |
| Parsing | Docling in a sandboxed subprocess |
| Observability | structlog, OpenTelemetry, Prometheus |
| Quality | pytest, ruff, mypy, CI workflow |
| Frontend | two static HTML pages served by the API; a Next.js `frontend/` folder also existed and was never read |

## 4. Data model [session]

- `documents` (tenant_id, file_hash, filename, content_type, size, s3_key), `jobs`, `chunks`, `audit_log`
- `complaint_cases` (tenant, tracking_id, title, description, triage_path, department, priority, status, ward, location, report_count, severity_score, AI draft and citations, approval, SLA and escalation, resolution)
- `complaint_reports` (case, citizen_uid, name, contact, description, photo, location, rating)
- `complaint_notifications`, `escalation_events`, `resolution_memories`
- Firestore: `users`, `notifications`, `case_signals`. Server is the only writer.

## 5. API [session]

| Route | Access |
|:--|:--|
| `GET /v1/auth/config` | public |
| `GET /v1/auth/me`, `POST /v1/auth/profile` | any signed-in user |
| `POST /v1/admin/users/{uid}/role` | `ADMIN_TOKEN` |
| `POST /v1/admin/jobs/{id}/replay` | `ADMIN_TOKEN` |
| `POST/GET /v1/documents`, `DELETE /v1/documents/{id}`, `GET /v1/jobs/{id}`, `POST /v1/query` | `API_TOKEN` + `X-Tenant-ID` |
| `POST/GET /v1/complaints`, `/stats`, `/upload-signature`, `/{id}`, `/track/{tracking_id}` | signed in; citizens only their cases |
| `/v1/complaints/escalations`, `/sla-check` | dept_head, commissioner |
| `POST /{id}/approve-answer` | junior_officer, dept_head, commissioner |
| `GET /{id}/assistant`, `POST /{id}/resolve` | dept_officer, dept_head, commissioner |
| `POST /{id}/feedback` | citizen |
| `/healthz`, `/readyz`, `/metrics` | public |

Roles: `citizen`, `junior_officer`, `dept_officer`, `dept_head`, `commissioner`. Claims: `role`, `tenant_id`, `department`, `ward`. Unknown role means `citizen`.

## 6. Decisions

Full text of D0.1 to D10: `git show d193081:docs/context/decisions.md`.

| ID | Decision |
|:--|:--|
| D1 | One `jobs` row per job; replay history in `audit_log` |
| D2 | Clear the lease when queued or retrying |
| D3 | Reconciler reclaims expired `processing` jobs |
| D4 | Replay increments `lease_epoch`, never resets it |
| D5 | Chunks carry `(job_id, lease_epoch)`; persist is delete-and-insert |
| D6 | 200 ms P95 for retrieval only; rerank 5 s; `ts_rank_cd` + GIN; HNSW m=16, ef_construction=64, ef_search=40 |
| D7 | Celery Beat runs reconcile under a PostgreSQL advisory lock |
| D8 | RabbitMQ only wakes workers; PostgreSQL is the ledger |
| D9 | Separate `ADMIN_TOKEN` |
| D10 | Docling in a sandbox |
| D13 | Tenant from `X-Tenant-ID` [session] (see section 8) |
| D17 | Firebase Auth with custom-claim roles [session] |
| D21 | Citizens see only their own reports and notifications [session] |

D11, D12, D14 to D16 and D18 to D20 were not read in full. Code comments tie D14 to D19 to the grievance features.

## 7. Engineering rules [session, git]

1. One module writes job status.
2. Every state-changing job write carries `lease_epoch` and returns a boolean that the caller checks.
3. Never update or delete chunks by `document_id` alone.
4. Publish after commit; set `dispatched_at` only after the broker confirms.
5. Retry timing lives in the database, not worker memory.
6. Timing: soft limit < hard limit < lease (540 < 600 < 900 s), checked at startup.
7. Empty tokens reject requests.
8. No secrets in code, tests or docs. Dependencies change with the lockfile.
9. Record decisions when made.

## 8. Requirements from the audit: build these in from the start

1. Escape all user and AI text in the UI; add a Content-Security-Policy. Keep no admin token in the browser.
2. Check department and tenant on every case action, through one function. Department roles must have a department.
3. Derive the tenant from the credential, not a header (replaces D13).
4. Make document dedup unique on `(tenant_id, file_hash)`.
5. Give citizens their own response model: no other reporter's text or location, no unapproved AI draft, no officer email.
6. Require verified email, rate-limit submissions, limit photo size and type.
7. Record the acting user's `uid` for role changes, approvals and resolutions.

## 9. Configuration names

`DATABASE_URL`, `BROKER_URL`, `S3_*`, `ELASTICSEARCH_URL`, `NEO4J_*`, `EMBEDDING_*`, `RERANK_URL`, `LLM_*`, `API_TOKEN`, `ADMIN_TOKEN`, `CORS_ORIGINS`, `FIREBASE_*`, `CLOUDINARY_*`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `LOG_LEVEL`.

The surviving `.env` had Firebase web settings, Cloudinary settings and `CORS_ORIGINS`. It had no `API_TOKEN`, `ADMIN_TOKEN` or Firebase service account entry. Other entries were not checked.

## 10. Open questions

- Embedding and LLM providers (D-EMB, D-LLM were open in the initial commit).
- Are Elasticsearch and Neo4j needed in the first version?
- Which frontend: Next.js or static pages?
- Single municipality or multi-tenant?
- The product spec (`docs/p1-grievance-rag-spec.md`) is lost, so remaining P1 goals must be restated.
- A separate `aicte-grievance/` subproject existed; its scope is unknown here.
