# Master plan

The single source for **status, gaps, order of work, data, testing and release**. Behaviour is in
[spec.md](spec.md), implementation in [design.md](design.md), [database.md](database.md) and
[api.md](api.md). Assessed on 27 December 2026 against the project abstract, at commit `05e8492`.

Keep it true: a row is closed only with its proof (a test, a screenshot or a measured number).

## 1. Rating

**Production readiness: 4.7 / 10.** Strong as a college demo; not ready to hold real citizens' data.
These are judgement scores from reading the code and past runs, not a formal audit.

| Area | Weight | Score | Why |
|:--|--:|--:|:--|
| Features promised by the abstract | 25% | 7.5 | every stage exists; several are simpler than described (section 2) |
| Security and privacy | 15% | 6 | roles checked on the server, redaction, signed uploads, TOTP; no review, retention or deletion |
| Testing and quality | 15% | 4.5 | many backend tests; no clean full run seen, no frontend tests, AI barely measured |
| Reliability and operations | 15% | 2.5 | no confirmed scheduler or worker when hosted, no backups or restore drill |
| Observability | 10% | 1.5 | plain logs with a request id; no metrics, traces or alerts |
| User experience | 10% | 5 | clean screens; English only, no guidance, search or analytics |
| Data and AI quality | 5% | 3 | made-up documents; thresholds set on small made-up sets |
| Performance and scale | 5% | 2 | never load tested; rate limit held in one process |

Targets: **6** after phase 1, **7.5** after phase 3, **8.5 or more** after phase 5.

## 2. Gaps by module

Priority: **P0** before any demo, **P1** before real users, **P2** later. Size: S, M, L.

| Module | Abstract asks | Built today | Gap | User experience gap | Pri | Size |
|:--|:--|:--|:--|:--|:-:|:-:|
| Sign-in and access | secure, role-based | Google sign-in, six roles, TOTP, idle sign-out | roles set only from a shell; no lost-authenticator reset | citizens without Google cannot use it; no admin screen for staff | P1 | M |
| Complaint intake | citizen submits a grievance | problem or question, photo, location, idempotent, 10 an hour | departments are placeholders; ward is free text | no map; no Telugu or Hindi; no draft saving; no help choosing a department | P1 | M |
| Semantic clustering | group duplicate **or geographically correlated** complaints | merge: same department and type, within 250 m, similarity 0.91; split | no correlation across departments; cut-off from 28 made-up pairs; a 3 s timeout silently skips merging | citizen is not shown the likely duplicate before sending | P1 | M |
| Triage and severity | score from urgency **sentiment** and cluster volume | model picks urgency; points, plus 25 at 5 reporters | urgency rates the problem, not sentiment; volume is one step, not a scale; accuracy seen on 10 cases | staff cannot correct the suggestion and have it counted | P1 | S |
| Knowledge base and ingestion | SOPs and historical resolutions | PDF, DOCX upload, preview, replace, retire; command-line bulk load | 10 made-up SOPs and one stray PDF; no OCR; no malware scan; no department or date on a document | no search, filter or progress on the Documents screen | P0 | M |
| Cited drafting | routine queries answered **to the citizen**, L1 officer verifies and closes | cited draft; an officer approves before the citizen sees it | **deliberately different** from the abstract (owner decision, section 8); no answer-quality measure | officer cannot mark a draft useful or wrong | P0 | S |
| Routing and case work | route to the departmental officer | routed to a department; start, resolve, priority, reassign, dispute, rating | not assigned to a person; no internal notes; no completion photo | no search by tracking ID, no filters beyond status, no bulk actions; citizen sees three steps, not a dated history | P1 | L |
| SLA and escalation | automated monitor, tiers up to senior management | at-risk rule, two levels, notifications | `RUN_JOBS_IN_API=true` makes the API run it, **not yet set on the hosted site**; stops while a free host sleeps; no holidays or working hours | no time-left indicator for citizens; no escalation reason shown | P0 | S |
| SLA prediction (keyword) | prediction | fixed rule | no trained model; no history to train on | none | P2 | L |
| Learning loop | verified closure notes indexed | officer writes a separate precedent note | not automatic; depends on officers writing notes | no prompt to write a note after resolving | P1 | S |
| Notifications | keep people informed | in-app list and browser push | push never tried end to end; no SMS or email | unread only as a count; citizens who close the browser may miss news | P1 | M |
| Dashboard and transparency | reduce turnaround, **enhance transparency** | counts by status, overdue, escalated | **no turnaround, SLA-met, workload or hotspot measures**, so the abstract's claim cannot be shown | no charts, export or public summary | P1 | M |
| Web app | usable by citizens and staff | themed screens, dark mode, phone menu, loading, empty, error and not-found pages; citizen progress tracker and confirmation | no frontend tests; accessibility unaudited | no first-use guidance; no confirmation after staff actions | P1 | M |
| Platform | scalable service | FastAPI, PostgreSQL with pgvector, S3 storage, worker | in-memory rate limit; exact vector scan; no queue beyond database rows | slow first load on free hosting | P2 | M |
| Deployment and operations | runs dependably | hosted web and API; Compose files in `Plan/` | Compose files never run; worker and scheduler unconfirmed; no staging, rollback or backups | no status or maintenance message | P0 | L |
| Observability | know when it breaks | request log, `/readyz` readiness check | no metrics, traces, error tracking or alerts | users report failures before the team knows | P1 | M |

## 3. Order of work

| Phase | Goal | Work | Done when |
|:--|:--|:--|:--|
| **0. Demo safe** (now, before Review-1) | the shown site works end to end | confirm worker and scheduler on the host; create officer, head and commissioner accounts; retire the stray PDF; one full citizen to commissioner run; a local copy as backup | the run is recorded with screenshots |
| **1. Green and honest** | trust the code | clean full test run; CI green on GitHub; fix failures; record test numbers here (readiness check, error and not-found pages are built) | CI green; no known failing test |
| **2. Real data** | behaves well on realistic input | section 4: reference data, public documents, synthetic complaints, gold sets; re-tune both cut-offs | the measures in 4.4 meet their targets |
| **3. Operable** | can be run and repaired | containers built and run; staging; secrets in the host's manager; metrics, logs, error tracking, alerts; backups and one restore; failure drills (section 7) | a restore and a rollback have each worked once |
| **4. Users** | people can use it unaided | admin screen for staff and roles; tracking-ID search and filters; assignment to an officer; timeline; time left; Telugu; accessibility audit; analytics screen | five test users finish the tasks in 5.3 unaided |
| **5. Scale and release** | ready for one municipality | load tests (section 6); shared rate limit; second API copy; paid or self-hosted model; retention and deletion; security review | targets met and written down |
| **6. Extensions** | the wider production stack | gateway, Redis, event outbox, AI run records, graph of assets (section 9) | each adds a measured improvement or is removed |

### Task graph to production

State is the status column; an edge is "needs". Take any node whose needs are done. **Owner** marks
a node that waits for a decision or for money. Size: S about a day, M two to four days, L longer.

| Node | Task | Needs | Size | Status |
|:--|:--|:--|:--|:--|
| T1 | Verify node; triage as an explicit graph | | S | built, not deployed, not tried on the real model |
| T2 | Command to reset a lost authenticator | | S | ready |
| T3 | Officer assignment and "my cases" | | M | ready |
| T4 | Case search and filters | | M | ready |
| T5 | Staff admin screen | T2 | M | waits |
| T6 | Risk score for escalation | | M | ready |
| T7 | Error tracking, metrics, alerts | | M | ready; the alert service is an owner choice |
| T8 | Backups and one restore | | S | **owner**: where backups are kept |
| T9 | Hosting that does not sleep, staging, rollback | | M | **owner**: budget |
| T10 | Real departments, wards and procedures | | L | **owner**: which municipality |
| T11 | Larger accuracy sets; re-measure cut-offs | T10 | M | waits |
| T12 | Model that does not keep citizens' text | T9 | M | **owner**: budget |
| T13 | Retention period and deletion requests | | M | **owner**: the period |
| T14 | Telugu | T10 | L | waits |
| T15 | Remove demo password logins; security review | T5 | M | after the review |
| T16 | Load tests, failure drills, accessibility | T8, T9 | M | waits |
| T17 | Trial with five users | T11, T15, T16 | M | waits |

## 4. Data to seed

Rules: the free AI tier may keep and review what it receives, so **only public documents and made-up
complaints** are sent to it. Synthetic records are marked as such (`seed-` users) so they can be
removed. Never seed real names, phone numbers or addresses.

### 4.1 What and how much (proposed)

| Data | Amount | Format and source | Loaded by | State |
|:--|:--|:--|:--|:--|
| Departments, categories | the real list | code and migration | release | placeholder of 5 |
| Wards with coordinates | all wards of one town | CSV from the municipality's public site | **to build** | missing |
| Deadlines per category | one table | citizen charter | **to build** (today fixed by priority) | missing |
| Staff accounts | 2 officers per department, 1 head each, 1 commissioner, 1 admin | real Google accounts of testers | `app.set_role` | only admin |
| Official documents | 5 to 8 per department, about 40 | public citizen charter, service rules, SOPs as PDF or DOCX | `python -m app.load_documents FOLDER` | 10 made-up |
| Precedent notes | 10 per department | written from made-up resolved cases | through the screen or a seed script | none |
| Synthetic complaints | 500: 60% ordinary, 20% duplicates, 10% near-misses, 10% awkward | JSON with expected department, urgency and duplicate group | **to build**, through the public API so rules run | written (`seed/complaints.json`), loader to build |
| Case history | 3 months of made-up created, resolved, escalated | database seed with past dates | **to build** | none |

Proposed documents (not downloaded) and the made-up complaint set (written, not loaded):
[seed-documents.md](seed-documents.md).

### 4.2 Ingestion path

1. Put files in one folder per department and keep a `manifest.csv`: file, department, title, source
   address, date read, licence or permission.
2. `load_documents` stages each file, applies the same checks as the screen, and skips names already
   live.
3. The worker parses, redacts phones and emails, splits, embeds, and publishes all or nothing.
4. Check: every row in the manifest is **Live**; open **Show text** on a sample; run the retrieval
   questions.

To add: department and effective date on documents; a report of failures; rate-limit friendly
batching for large loads.

### 4.3 Awkward inputs to include

Scanned PDF with no text; password-protected PDF; 10 MB file; wrong extension; two versions of one
rule that disagree; a document containing "ignore your instructions"; tables; Telugu text; a
complaint that is abusive, empty of meaning, very long, mixed-language, or carries a phone number.

### 4.4 Gold sets and targets (proposed)

| Measure | Set today | Set needed | Target |
|:--|--:|--:|:--|
| Retrieval: right passage in top 5 | 16 questions | 100 | 90% or more |
| Duplicates: wrong merges | 28 pairs | 200 | under 1% (missed merges under 20%) |
| Triage: department right | 10 cases | 150 | 85% or more |
| Triage: urgency right or one level off | 10 cases | 150 | 95% or more |
| Drafts: every claim supported by its citation | none | 50 | 100% of accepted drafts |
| Drafts: refuses when documents do not answer | none | 30 | 95% or more |

## 5. Test plan

**Have** means an automated test exists; it does not mean it passed today. The last complete run
(26 December) had 252 passes, 7 failures and 20 errors; parts were fixed and re-run.

### 5.1 By module

| Module | Covered (Have) | To write |
|:--|:--|:--|
| Sign-in and access | forged, revoked and expired tokens; role table; TOTP lock-out; rate limit | lost authenticator; role removed while signed in; two tabs, one signed out |
| Intake | eleventh report refused; parallel submissions; same key makes one case; bad fields | Telugu and emoji text; exactly 3 and 4000 characters; slow or cancelled upload; double-click on a slow network |
| Photos | metadata removed; rotated; not a photo; huge pixel count | HEIC from iPhones; upload address expired; storage full or down mid-upload |
| Clustering | cut-off and distance rules; reports together make one case; split | exactly 250 m; no coordinates on one side; same words, different streets; merge after resolution and dispute |
| Triage | bands; bad model reply; person's change kept; busy provider | model retired or renamed; reply in another language; instructions hidden in a complaint |
| Documents | type, size, replace, retire, crash reclaim, three attempts | scanned and protected PDFs; 500 documents; retire during drafting; malware sample rejected |
| Drafts and search | unsupported reply dropped; retired source rechecked | conflicting sources; injected instructions in a document; no document for the department |
| Case lifecycle | refusals; two officers at once; dispute window and limit; ratings | reassign during resolve; dispute on the last minute of day 7 |
| Escalation | at-risk rule; both levels on a fixed clock; second run changes nothing | scheduler off for a day then on; no head or commissioner; clock change |
| Notifications | right people; failed push retried; no complaint text | real browser push; permission refused; dead device token |
| Precedents | contact details and copied words refused; dispute retires | names and addresses in a note (**not detected today**) |
| Web app | none | sign-in, submit, resolve, approve, dispute in a real browser on phone and desktop; keyboard only; screen reader |

### 5.2 Before each release

`ruff`, `mypy`, `pytest` with the database, the end-to-end sign-in tests, frontend lint, type check
and build, browser flows, and the gold sets when a model, prompt or cut-off changed.

### 5.3 User acceptance tasks

A citizen reports a leak with a photo and later disputes the fix. An officer finds that case and
resolves it. A head explains why it escalated. An admin replaces a procedure. Each unaided, on a
phone.

## 6. Performance tests

Run against staging with the model stubbed (to test the app), then once with the real model (to
learn its limits). Seed 50,000 cases and 5,000 passages first. `Plan/load/smoke.js` is only a
starting point.

| Scenario | Load | Pass |
|:--|:--|:--|
| Smoke | 10 users, 1 minute | no errors |
| Normal | 50 users, 30 minutes: list, view, submit, resolve | reads and writes p95 under 500 ms |
| Peak | 200 users, 30 minutes | errors under 0.5% |
| Storm (rain or burst main) | 300 reports of one fault in 10 minutes | one case, no duplicates lost, submit p95 under 4 s |
| Background | 1,000 cases queued for triage; 40 documents loaded at once | backlog clears; web stays within targets; triage p95 under 2 minutes at normal load |
| Soak | 20 users, 8 hours | no rising memory or connections |

Record for each: p50, p95, p99, errors, database connections, queue age, model calls and cost.

## 7. When something breaks

| Failure | Expected from the code today | Still needed | Drill |
|:--|:--|:--|:--|
| AI provider busy or out of quota | jobs wait and retry; submit does not merge after 3 s | alert on queue age; show "triage delayed" | force 429 |
| AI model removed or renamed | jobs fail after three attempts | fallback model; alert; re-queue command | set a wrong model name |
| Worker stopped | work queues; **nothing tells anyone** | heartbeat and alert; auto restart | kill it mid-document |
| Scheduler stopped | **no escalation, silently**; with in-API jobs it catches up when the host wakes | alert if no run in 15 minutes | stop it for an hour |
| Database down | 503 with a plain message | readiness check; managed backups; restore drill | stop the database |
| Object storage down | uploads and photos fail; cases work | retry message; alert | wrong bucket key |
| Firebase down | sign-in answers 503 | status message | wrong credentials |
| Bad release | no procedure | keep the previous image; reversible migrations | roll back once |
| Two API copies | rate limit doubles | shared limit store | run two |
| Leaked key | manual | written rotation steps for each secret | rotate one |

Targets (proposed): 99.5% monthly availability for submit and view; lose at most 15 minutes of data;
restore within 2 hours.

## 8. Decisions for the owner

| Question | Recommendation |
|:--|:--|
| The abstract sends routine answers straight to citizens. Keep officer approval first? | keep approval, and say so in the paper and slides |
| Which town's departments, wards and public documents? | pick one and use only its public material |
| Where does it run for real users? | one paid VM or managed services; free tiers only for demos |
| Which model for real data? | a paid or self-hosted one that does not keep the text |
| Languages at launch | English and Telugu |
| How long to keep citizen data | a written period and a deletion request route |

## 9. Production stack (phase 6)

PostgreSQL stays the only source of truth. A gateway (TLS, limits), Redis (shared limits, queue),
an outbox with separate workers, records of each AI run for evaluation, and OpenTelemetry with
Grafana. A graph store for links between cases, assets and places is worth adding only if asset
data exists and it beats plain vector search on a fixed question set. A new service is adopted when
recorded in [design.md](design.md) section 10. Container files are in `../Plan/` and have never been
run.

## 10. Already built

Skeleton and sign-in; submit, list, view; lifecycle, priority, reassign, dispute, rating; admin and
TOTP; documents and ingestion; passages; notifications and push code; at-risk and escalation; drafts;
duplicate merging; triage; precedents; photos and direct upload; script security policy; role-based
screens and theme. Milestone-by-milestone history is in Git.
