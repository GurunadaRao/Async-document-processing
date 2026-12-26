# Plan

Order of work. Behaviour: [spec.md](spec.md). Architecture: [design.md](design.md).
Data: [database.md](database.md). Routes: [api.md](api.md).
Milestones with screens end with a manual walkthrough in the browser. Rows are in build order.

The demo target is one laptop on `localhost`. Public hosting is optional.

| # | Milestone | Done when | Needs | State |
|:--|:--|:--|:--|:--|
| 1 | Skeleton, Google sign-in, access policy | backend checks and frontend build pass | | done; real sign-in not yet tried |
| 0 | Prove the outside services (below) | each check has worked once, or its fallback is chosen | the owner's Firebase and Gemini access | waiting on keys; run `app.check_setup` |
| 2 | Foundations (below) | listed below | 1 | done |
| 3 | Submit, list and view cases | a citizen sees only their own; a "Not sure" case is visible only to its reporter and the commissioner; an officer sees their department and their own reports; hidden fields absent; 11th report in an hour refused | 2 | done; walkthrough on the Auth emulator |
| 4a | Start, resolve, answer by hand, rate | these transitions tested. **First demo** | 3 | done; walkthrough on the Auth emulator |
| A1 | `admin` role, authenticator enrolment and sign-in, second-factor guard for `admin`, `dept_head`, `commissioner` | on a test-only route: admin without a code 403, with a code 200, non-admin 403, write with a sign-in over 1 hour old 403; head and commissioner without a code 403 | 2, Identity Platform | guard and screens built; screens tried with faked TOTP replies; a real code still to try |
| 4 | Change priority, reassign, dispute, idle sign-out | every transition in spec section 4 has a test, including dispute limits and a rating sent during a dispute | 4a, A1 | done; walkthrough on the Auth emulator, commissioner second factor faked |
| A2 | Upload, list, retire, replace | type, size, duplicate and replacement rules tested; a maximum-size file uploads through the frontend | A1 | done; walkthrough on the Auth emulator, admin second factor faked |
| A3 | Ingestion worker and preview; `AI_ENABLED`; redaction of phones and emails | a crash, a failure and a rate limit leave nothing searchable; reclaim, backoff and attempt limit tested | A2, Gemini key | done; one made-up document read with the real embedding model |
| A4 | Officer sees cited passages | with the real model, a known question returns the expected passage; retired documents never do. **Second demo** | A3, 4a, Gemini key | built; passed on 16 made-up procedures (`evaluation/`); real documents still to try |
| 4b | Notifications: website list, then FCM push; `app/worker.py` push loop (A3's ingestion runs beside it) | each event in spec section 6 reaches the right users once in the list; a rejected token is removed; a push arrives in a real browser | 4 | built; needs a VAPID key and one push in a real browser |
| 6 | At-risk prediction and escalation | each at-risk rule, both levels and their notifications tested against a fixed clock; a second run changes nothing | 4b | done; walkthrough on the Auth emulator, second factor faked |
| 7a | AI drafts for questions | design first: when the worker drafts, and the API for it. No draft visible to a citizen before approval; a draft citing a retired document is refused | A4 | done; walkthrough with the real models on a made-up document, second factor faked |
| 7b | Duplicate merging and split | design first: similarity measure and threshold, stored report embeddings, boost and split queries, locking. Boundaries tested | 4, A3 | done; cut-off set on made-up pairs; walkthrough with the real model, second factor faked |
| 7c | Triage agent: classify, retrieve, score, route, draft | design first: queue, stored result, routing and staff screens. Score boundaries tested; bad model output, AI off and a person's earlier change leave the case as it was. **Third demo** | 7a, 7b, Gemini key | done; walkthrough with real models on a made-up document, second factor faked |
| 7d | Precedent notes and indexing | design first: storage and routes. Only a confirmed note is searchable; a dispute or retirement removes it; no report text is copied | A4, 4 | done; walkthrough with the real embedding model on made-up cases, second factor faked |
| 8a | Photos | design first: storage, routes, limits. Type, size and metadata removal tested | 3 | built with direct upload, documents moved too; no real bucket yet |
| 8b | Hardening | script CSP with nonces; upload still works; one full run from citizen to commissioner | all | CSP built and checked on sign-in and notifications; upload under it and the full run still to do |
| 5 | Public demo hosting (optional) | the 4a walkthrough works over HTTPS; the domain is authorised in Firebase | 4a | |

## Milestone 0: prove the outside services

Small throwaway checks, before building on them.

| Check | Fallback |
|:--|:--|
| Real Google sign-in, with a service account key on the server | none; required |
| Identity Platform upgrade, TOTP enabled, one account enrolled, claim read from a real token | own TOTP in the backend, or no second factor for the demo: owner decides |
| One Gemini embedding call and one draft call with the models in design section 8 | another free provider |
| VAPID key and one push on localhost | website list only |

## Milestone 2 contents

- Database dependencies and lockfile, `VMAX_DATABASE_URL` and `TEST_DATABASE_URL`, compose healthcheck,
  Postgres in CI, the `vector` extension, and the milestone 2 tables of `db/schema.sql` including
  `staff`.
- One department list in code, matching the database check.
- Move modules into the layers of design section 1; errors take the shape in `api.md`.
- Policy (`domain/policy.py`):
  - actions `SUBMIT, VIEW, APPROVE_ANSWER, ASSIST, START, RESOLVE, SET_PRIORITY, REASSIGN, SPLIT,
    RATE, DISPUTE`, each with explicit roles; `MANAGE_DOCUMENTS` comes with `admin` in A1;
  - `RATE` and `DISPUTE` need only that the user is a reporter;
  - `view_as(user, department, reporter_uids)` returns `staff`, `citizen` or nothing;
  - `case_scope(user)` returns all, department and own, or own only (a department role without a
    department).
- `set_role` writes the event and `staff` row as in design section 6.
- `auth.py`: 503 for server faults. Guard the Auth emulator setting.
- Frontend: handle a failed `/v1/auth/me` call; remove `cacheComponents` and `partialPrefetching`.
- CI uses `uv sync --locked`; ignore service account key files in git.

Done when: upgrade, downgrade, upgrade succeeds on an empty database, and tests show the policy
table of spec section 2 for every existing role; errors in the `api.md` shape; 503 for a
credentials fault and 401 for a bad or revoked token; startup refusing an unguarded emulator;
`set_role` changing nothing when the event cannot be written; the department list matching the
database.

## If time runs out, cut in this order

1. 5 public hosting.
2. 8a photos.
3. 8b hardening (the rules in `AGENTS.md` still apply).
4. Browser push in 4b; keep the website list.

Everything else is promised by the project abstract. If these cuts are not enough, ask the owner.
`database.md`, `db/schema.sql` and `api.md` are extended when a "design first" milestone is
designed.

## Open questions for the owner

| Question | Affects |
|:--|:--|
| Due date and team size | how far down the cut list to plan |
| Will the guide accept rule-based prediction, not a trained model? | 6 |
| Gemini API key, added to `.env` by the owner | 0, A3 |
| Upgrade Firebase to Identity Platform and enable TOTP | 0, A1 |
| Real department names and ward list | nothing yet; placeholders are used |
| Confirm the **(proposed)** values in the spec | nothing; built as written until changed |
| How long to keep citizen data, and how to delete it on request | before real citizens |
| What was in `aicte-grievance/`, and is any of it wanted? | nothing yet |
