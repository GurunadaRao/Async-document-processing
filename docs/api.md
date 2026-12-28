# API contracts

All routes are under `/v1`, except `GET /healthz` (the process runs) and `GET /readyz` (the database
answers too; `503` if not). Neither needs a token. The browser calls them through Next.js.

## Conventions

- JSON with `snake_case`; times are ISO 8601 UTC; ids are UUIDs.
- `Authorization: Bearer <Firebase ID token>` on every route except `/healthz`, `/readyz` and `/v1/auth/config`.
- Errors: `{"error": {"code": "...", "message": "..."}}`. Messages never include internal detail.
- Lists: `?limit=20&cursor=...` (limit 1 to 100), returning `{"items": [], "next_cursor": null}`.
  The cursor is opaque.
- Unknown request fields are rejected.

| Status | Code | When |
|:--|:--|:--|
| 400 | `bad_request` | malformed body or cursor |
| 401 | `unauthorized` | missing, invalid, expired or revoked token |
| 403 | `provider_not_allowed`, `email_unverified`, `second_factor_required`, `sign_in_too_old`, `forbidden` | known caller, not allowed |
| 404 | `not_found` | absent, or the caller may not view it |
| 409 | `invalid_state`, `duplicate_document`, `stale_draft` | wrong or changed state, file already present or already being replaced, draft cites a retired document |
| 413 | `file_too_large` | over 10 MB |
| 415 | `unsupported_type` | signature is not PDF or DOCX |
| 422 | `validation_failed` | field rules; adds `"fields": {"name": "reason"}` |
| 429 | `rate_limited` | with `Retry-After` |
| 500 | `internal` | unexpected fault; no detail |
| 503 | `unavailable` | a dependency is down or not configured |

## Session

| Route | Response |
|:--|:--|
| `GET /auth/config` | `{apiKey, authDomain, projectId, appId, messagingSenderId, vapidKey, authEmulatorUrl}` (the last is `null` except in emulator mode) |
| `GET /auth/me` | `{uid, email, role, department}` |
| `POST /auth/logout` | `204`; signs the caller out on every device |
| `GET /departments` | `{"items": ["Water", "Roads", "Sanitation", "Electricity", "Other"]}`; the form adds "Not sure", sent as `Unassigned` |

Authenticator codes need a Google sign-in but no second factor:

| Route | Request | Response |
|:--|:--|:--|
| `GET /auth/totp` | | `{enrolled, verified}` |
| `POST /auth/totp/setup` | | `{secret, uri}`; sign-in under 1 hour old; `409` if already set up |
| `POST /auth/totp/verify` | `{"code": "123456"}` | `204`; `422 wrong_code`, `429` after five, `409` if not set up |

A staff route without the code answers `403 second_factor_required`.

`GET /auth/me` returns `{uid, email, role, department, scope, sections}`. `scope` is `own`,
`department_and_own` or `all`; `sections` lists the screens this user's menu offers, in order.

`GET /cases/summary` returns `{by_status, overdue, escalated}` over the caller's scope; the last two
are `null` for someone who sees only their own cases. `GET /cases?escalated=true` lists unresolved
escalated cases in the caller's department or, for the commissioner, all of them.

## Cases

`POST /cases`, with header `Idempotency-Key: <uuid>`:

```json
{
  "type": "problem",
  "department": "Water",
  "ward": "Ward 4",
  "description": "Burst pipe on the main road",
  "latitude": 12.9716,
  "longitude": 77.5946
}
```

`201` with a case (citizen view) and `merged`, true when the report joined an open case. A repeat of the same key returns `200` with
the same case. Coordinates are optional but come together.

`GET /cases?status=open` and `GET /cases/{id}`. The shape depends on the caller's view.

Citizen view, for callers seeing a case as a reporter:

```json
{
  "id": "…",
  "tracking_id": "CMP-20261224-A1B2C3",
  "type": "problem",
  "department": "Water",
  "status": "open",
  "ward": "Ward 4",
  "created_at": "…",
  "resolution": null,
  "my_reports": [{"description": "…", "latitude": 12.9716, "longitude": 77.5946, "created_at": "…"}],
  "my_rating": null,
  "can_dispute": false
}
```

Staff view adds `priority`, `deadline_at`, `overdue`, `at_risk`, `escalation_level`, `report_count`,
`reports` (description, coordinates, time; no reporter identity), `draft_answer`,
`draft_citations`, `draft_state`, `draft_stale`, `events` and `allowed_actions`.

The four draft fields are filled only for those who may approve a question's answer, or resolve a
problem, else `null` (and `draft_stale` false). `draft_state` is `waiting`, `ready`, `none` (the documents do not answer it) or
`failed`, and `null` for a resolved case or a problem not judged routine. A citation is
`{kind, document_id, filename, page, text}`.

Staff also get `triage`, `null` for a case never queued: `{state, suggested_department, route,
urgency, reason, severity}`. `state` is `waiting`, `done`, `failed` or `skipped` (resolved before its turn); `route` is `routine` or
`site_visit`; the other fields are `null` until the case is classified, or if the reply was refused.

Staff also get `dispute` (`{reason, created_at}` or `null`).

List items carry `id, tracking_id, type, department, status, ward, created_at, resolution, excerpt`;
staff items in their scope add `priority, deadline_at, overdue, at_risk, escalation_level,
report_count`.
A staff member's own case outside their department uses the citizen item. Lists omit `my_rating`,
`can_dispute` and `allowed_actions`.

An event is `{action, actor, detail, created_at}`. `actor` is `officer`, `reporter` or `system`;
uids are never returned. Actions: `submitted, started, resolved, approved, priority_changed,
reassigned, disputed, rated, escalated, drafted, merged, split, precedent_added,
precedent_retired`. `detail` holds only `level`, `from` and
`to`, never free text.

Staff reports carry an `id`, used to split one off. `split` is allowed to the commissioner while the
case is unresolved and has 2 or more reports; an unknown report is 404.

`allowed_actions` uses the route names: `start, resolve, approve, priority, reassign, split,
dispute, rating`, and `passages` while the case is unresolved.

The UI shows buttons from `allowed_actions`; the server still checks each call.

### Actions

Each returns the updated case in the staff view, except dispute.

| Route | Body | From | Milestone |
|:--|:--|:--|:--|
| `POST /cases/{id}/start` | none | `open` | 4 |
| `POST /cases/{id}/resolve` | `{"resolution": "…"}` | `open`, `in_progress` | 4 |
| `POST /cases/{id}/approve` | `{"answer": "…", "sources_rechecked": false}` | `pending_approval` | 4 |
| `POST /cases/{id}/priority` | `{"priority": "high"}` | unresolved problem | 4 |
| `POST /cases/{id}/reassign` | `{"department": "Roads"}`, not `Unassigned` | unresolved | 4 |
| `POST /cases/{id}/dispute` | `{"reason": "…"}`, reporters only, citizen view returned | `resolved` problem, 7 days, once | 4 |
| `GET /cases/{id}/passages` | none; officer assistant roles only | any | A4 |
| `POST /cases/{id}/reports/{report_id}/split` | none | unresolved | 7b |

`POST /cases/{id}/rating` with `{"rating": 5, "comment": "…"}` returns `201` with the rating. An
unresolved case or a second rating is `409`.

Passages: `{"items": [{"document_id", "filename", "page", "text"}]}`, at most 5, nearest first; `503`
when AI is off or the provider cannot answer.

### Precedents

`POST /cases/{id}/precedent` with `{"note": "…", "confirmed": true}` returns `201` and the staff view.
Resolved cases only, by who may resolve (problems) or approve (questions); otherwise `403`, or `409`
if unresolved or a precedent already exists. 422 `contact_detail` for a phone number or email,
`copied_text` for 8 words in a row from a report. `allowed_actions` lists `precedent` when it may be
written. Staff see `precedent` as `{note, status}` or `null`; citizens never.

Passages and citations carry `kind`, `document` or `precedent`. For a precedent, `document_id` is its
id and `filename` reads `Precedent · Water`.

`GET /admin/precedents` (cursor) and `POST /admin/precedents/{id}/retire` take the rules of the admin
document routes. An item is `{id, department, note, status, created_at}`.

## Notifications

| Route | Request | Response |
|:--|:--|:--|
| `GET /notifications` | cursor | `{items: [{id, kind, case_id, tracking_id, created_at, read_at}], next_cursor, unread}` |
| `POST /notifications/{id}/read` | | `204` |
| `POST /devices` | `{"token": "…"}` | `204` |
| `DELETE /devices` | `{"token": "…"}` | `204`; called at sign-out |

Users reach only their own notifications and devices. A push contains `{case_id, tracking_id, kind}`.
A user keeps at most 10 devices. Signing out everywhere forgets them all. The website registers a
browser from its Notifications page.

## Uploads

An upload slot is `{upload_id, url, headers, expires_at}`. Send the file with
`PUT url` and exactly those headers, without the `Authorization` header, then finish.

| Route | Request | Response |
|:--|:--|:--|
| `POST /uploads/photos` | `{content_type, size_bytes}`: `image/jpeg`, `image/png` or `image/webp`, up to 8 MB | `201` upload slot |
| `GET /cases/{id}/reports/{report_id}/photo` | | `{url}`, valid 5 minutes; 404 unless the caller may read that report |

`POST /cases` takes an optional `photo_upload_id`. Each report in a case view has `id` and
`has_photo`. Errors: 404 `not_found` (nothing was uploaded), 413 `file_too_large`,
415 `unsupported_type`, 503 `unavailable` (no storage).

## Admin documents

All need the `admin` role and a second factor; writes need a sign-in under 1 hour old.

| Route | Request | Response |
|:--|:--|:--|
| `POST /admin/documents/uploads` | `{size_bytes}` | `201` upload slot |
| `POST /admin/documents` | `{upload_id, filename, replaces_id?}`, after the `PUT` | `202` document |
| `GET /admin/documents` | cursor | list of documents |
| `GET /admin/documents/{id}` | | document plus `passages: [{position, page, text}]` |
| `POST /admin/documents/{id}/retire` | | document |
| `POST /admin/documents/{id}/retry` | only `failed` | document |

Document: `{id, filename, status, attempts, error, size_bytes, replaces_id, created_at}`.

## Current code

Built today: `/`, `/healthz`, the Session routes above, and `POST /cases`, `GET /cases` and
`GET /cases/{id}`, and the start, resolve, approve, priority, reassign, dispute and rating actions.
The admin document routes are built. An upload without a `Content-Length` is 400. Uploads stay
`queued` until the worker runs with AI on.
`API_DOCS_ENABLED=true` serves `/docs` on the
API port for local work.
