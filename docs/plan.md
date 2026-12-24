# Plan

Order of work. Behaviour: [spec.md](spec.md). Design: [design.md](design.md).
Each milestone includes its screens and ends with a manual walkthrough in the browser.

| # | Milestone | Done when | Needs | State |
|:--|:--|:--|:--|:--|
| 1 | Skeleton, Google sign-in, access policy | backend checks and frontend build pass | | done; real sign-in not yet tried |
| 2 | Foundations (list below) | migrations upgrade and downgrade on an empty database; CI runs them; new tests pass | 1 | next |
| 3 | Submit, list and view cases | a citizen sees only their own; an officer only their department and their own reports; hidden fields absent; 11th report in an hour refused | 2 | |
| 4 | Start, resolve, answer questions by hand, change priority, reassign, rate | every transition in spec section 4 has a test. **First demo** | 3 | |
| 5 | Private staging deployment | the milestone 4 walkthrough works on staging | 4 | |
| A1 | `admin` role, authenticator enrolment and sign-in, admin route guard | on a test-only route: admin without a code 403, with a code 200, non-admin 403, write with a sign-in over 1 hour old 403; policy tests show admin refused other people's cases | 2 | |
| A2 | Upload, list, retire | type, size and duplicate rules tested; a maximum-size file uploads through the frontend | A1 | |
| A3 | Ingestion worker and preview | a crash and a mid-way failure leave nothing searchable; reclaim and 3-attempt limit tested | A2, embedding provider | |
| A4 | Officer sees cited passages | a known question returns the expected passage; retired documents never do. **Second demo** | A3, 4 | |
| 6 | Escalation | both levels tested against a fixed clock; a second run changes nothing | 4 | |
| 7a | Questions with AI draft and approval | no draft visible to a citizen before approval | A4, LLM provider | |
| 7b | Duplicate merging | radius, ward, meaning and 5-reporter boundaries tested | 4, embedding provider | |
| 8a | Photos | type and size limits and metadata removal tested | 3 | |
| 8b | Release hardening | script CSP with nonces, spending limit, backups restored once, one full run from citizen to commissioner | all | |

Until 7a adds AI drafts, questions are answered through `/approve` with a hand-written answer
(milestone 4).

## Milestone 2 contents

- Database dependencies and lockfile, `DATABASE_URL`, compose healthcheck, Postgres in CI, tables
  from design section 3 for cases, and the `vector` extension. `case_events`
  is created without `document_id`; A2 adds it with `documents`.
- One department list, used by the database and `set_role`.
- `policy.py`: explicit roles per action ending in a deny, `case_scope`, own-case view and rating.
  Today it would let a new `admin` role view every case.
- `auth.py`: 503 for server faults. Guard the Auth emulator setting.
- Frontend: handle a failed `/v1/auth/me` call; remove `cacheComponents` and `partialPrefetching`
  so a nonce CSP stays possible.
- CI uses `uv sync --locked`; ignore service account key files in git.

## Open questions for the owner

| Question | Blocks |
|:--|:--|
| Real department names and ward list | 2 |
| Confirm the **(proposed)** values in the spec | nothing; built as written until changed |
| Where will staging run? | 5 |
| Upgrade Firebase to Identity Platform and enable TOTP | A1 |
| Embedding provider; may documents and complaint text leave your server? | A3 |
| LLM provider | 7a |
| How long to keep citizen data, and how to delete it on request | 8b |
| What was in `aicte-grievance/`, and is any of it wanted? | nothing yet |
