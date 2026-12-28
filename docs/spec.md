# Product specification

What V-MAX does. **(proposed)** marks a value the owner has not confirmed; build it as written
until they say otherwise.

## 1. Purpose

A college project, designed for a whole municipality and run on a small scale.

Citizens of one municipality report problems and ask questions. Officers act on them against a
deadline. Admins maintain a pool of official documents that helps officers answer. An AI agent
triages new cases, duplicates are clustered, and cases likely to miss their deadline are escalated
early.

Words used here: a **case** is one issue; a **report** is one citizen's submission to a case;
an **SOP** is an official operating procedure; a **live document** is one that search can use.

## 2. Roles

| Action | citizen | junior_officer | dept_officer | dept_head | commissioner | admin |
|:--|:-:|:-:|:-:|:-:|:-:|:-:|
| Submit a case | yes | yes | yes | yes | yes | yes |
| View a case | own | own or department | own or department | own or department | all | own |
| Approve an answer | | department | | department | all | |
| Officer assistant (SOP passages) | | | department | department | all | |
| Resolve | | | department | department | all | |
| Start, change priority **(proposed)** | | | department | department | all | |
| Reassign department **(proposed)** | | | | | all | |
| Split a wrongly merged report **(proposed)** | | | | | all | |
| Add a precedent note **(proposed)** | | department | department | department | all | |
| Rate a resolved case | own | own | own | own | own | own |
| Dispute a resolution | own | own | own | own | own | own |
| Manage documents | | | | | | yes |

"own" means the user has a report on the case; anyone may view and rate their own case
**(proposed)**. Admins have no access to other people's cases. A department role without a
department has only the rights any reporter has on their own cases. An officer viewing their own
case outside their department gets the citizen view, and their list includes it.

Departments **(proposed placeholder)**: Water, Roads, Sanitation, Electricity, Other.
One fixed list, used everywhere. A citizen may instead choose **Not sure**: the case is
`Unassigned`, only the commissioner and its reporters see it, and the commissioner assigns it.
Its deadline runs from creation. A case cannot be moved back to `Unassigned`, and nobody can be
given `Unassigned` as their department.

## 3. Submitting

Ward is free text of 1 to 64 characters until the owner supplies a list **(proposed)**.

A report has: description (3 to 4000 characters), department category, type (`problem` or
`question`), ward, optional coordinates and, one photo (JPEG, PNG or WebP, up to
8 MB and 40 megapixels **(proposed)**). The citizen picks the
category and type **(proposed)**; triage (below) checks them.

Each user may submit 10 reports in any 60 minutes **(proposed)**; the next is refused with 429. Tracking ID: `CMP-YYYYMMDD-XXXXXX`.

### Triage

After a case is submitted, an AI agent triages it in fixed steps. Submitting never waits for it.

1. **Classify:** the department, whether it is routine (answerable from the documents) or needs
   work on site, and the urgency of the wording: low, medium, high or critical.
2. **Retrieve:** passages from the knowledge pool, including precedents.
3. **Score severity** (below) and set the priority from it.
4. **Route:** an `Unassigned` case goes to the suggested department **(proposed)**. A department the
   citizen chose is kept; a different suggestion is shown to staff, and the commissioner decides.
5. **Draft:** for a question, or a problem judged routine, a cited draft for staff. A problem stays
   a problem; an officer may use the draft in the resolution note.

Severity is urgency points (low 10, medium 35, high 60, critical 85), plus 25 from 5 distinct
reporters **(proposed)**. Priority is `critical` from 75, `high` from 50, `medium` from 25, else
`low`. Question cases keep their own deadline.

Triage may lower a priority but never moves a deadline later. A cited draft for a problem is shown
to those who may resolve it, to use or not; nothing is sent from it.

Triage never changes a resolved case, or a priority or department that a person has set. A
suggestion it cannot support is discarded. If AI is off or fails, the case stays as submitted and
officers work it by hand. Staff see the result, score and reasons; citizens see only the effect on
department, priority and deadline. Every change triage makes is recorded as the system's.

## 4. Case lifecycle

| From | To | Who | Effect |
|:--|:--|:--|:--|
| (new problem) | `open` | citizen | priority and deadline set |
| (new question) | `pending_approval` | citizen | 48 h deadline **(proposed)** |
| `open` | `in_progress` | officer who may resolve | |
| `open`, `in_progress` | `resolved` | officer who may resolve | resolution note required |
| `pending_approval` | `resolved` | officer who may approve | officer approves, edits or writes the answer |

| `resolved` problem | `open` | a reporter (dispute) | see below |

Any other change is refused (409). Two officers acting at once: the first wins, the second gets
409. A reassigned case keeps its status
and deadline.

Priority and deadline, in wall-clock time from creation:

| Priority | Deadline |
|:--|:--|
| critical | 4 h |
| high | 12 h |
| medium (default) | 48 h |
| low | 72 h |

A case starts `medium` and triage may change it. Anyone who may resolve may change the priority
of an unresolved problem case, which recalculates the deadline from the start of its clock
(creation, or the dispute) **(proposed)**. A
question's deadline does not depend on priority.

### Disputes

Within 7 days of resolution **(proposed)**, a reporter may dispute a problem case with a reason of
3 to 1000 characters. Once per case **(proposed)**. The case returns to `open` at escalation level 1,
so it can reach level 2 again; the department head is told, the deadline clock restarts, and
existing ratings are cleared so reporters rate the final fix. Questions cannot be disputed
**(proposed)**. Staff see the reason; other reporters do not.

## 5. Escalation

Level 1 (department head) when a case becomes at risk, and no later than 60 minutes before the
deadline; level 2 (commissioner) 60 minutes after it **(proposed)**. Applies to unresolved problem
cases. Each level happens once. At-risk, escalated and overdue cases are marked in officer lists.

### At risk

The prediction that a case will miss its deadline. It is a fixed rule, not a trained model, because
there is no history to learn from. An unresolved problem case that is not yet overdue is at risk
when **(proposed)**:

- a quarter or less of its time remains; or
- half or less remains, and it is not started or its department has 10 or more unresolved problem
  cases.

Citizens do not see it.

## 6. Closing

All reporters see the resolution. Each reporter may rate it once, 1 to 5, with an optional comment.

### Notifications

Shown on the website and sent as a browser push through Firebase Cloud Messaging (FCM) to users
who allow it. No email or SMS. A push carries the tracking ID and what happened, never complaint
text. The website list is the record; a push may be missed.

| Event | Told |
|:--|:--|
| submitted, started, resolved | reporters |
| disputed | reporters and department head |
| escalated | department head (level 1), commissioner (level 2) |
| assigned: submitted into a department, or reassigned | that department head |

Where there is no department head, including `Unassigned` cases, the commissioner is told instead.

## 7. Duplicate reports

A new report joins an unresolved case of the same department and type **(proposed)** when it is within 250 m (same ward if
either lacks coordinates) and means the same thing. From 5 distinct reporters the priority rises
one level, once, through the severity score (section 3), with or without AI; an automatic change
only ever shortens a deadline. A commissioner can split a wrongly merged
report into its own case **(proposed)**.

The comparison happens during submission, so the citizen gets the right tracking ID at once. If AI
is off or does not answer within 3 seconds, the report gets its own case **(proposed)**.

Place and meaning are both compared with the case's first report, so a case cannot drift as reports
join it. The person who joins sees the shared tracking ID and only their own report. The rise from 5
reporters leaves alone a priority that a person has set. A split report becomes a case whose clock
starts when the report was made; its reporter is told, and a question gets a new draft.

## 8. Knowledge pool

- Admins upload PDF or DOCX files up to 10 MB **(proposed)**, preview the extracted text, list and
  retire them. A new upload may replace an older document.
- A document is live only after its whole ingestion succeeds. A retired or replaced document never
  appears in search.
- The same file cannot be live or queued twice.
- Officers see relevant passages with the source document on the case page.
- AI may draft an answer with citations (section 3). **No AI text reaches a citizen until an
  officer approves it.** A draft citing a retired document must be checked again before approval: the officer is warned and
  confirms that they checked the answer against current documents.
- A question's draft is prepared in the background. Only those who may approve its answer see the
  draft and the passages it cites. When no passage is close to the question, the AI may search once more with other words. If none is
  close then, or the documents do not answer it, there is no draft,
  and the officer writes the answer. A draft that says more than the passages it cites is discarded
  by a second AI check.

### Precedents

How past resolutions improve later ones, without retraining a model.

- On a resolved case, an officer may write a precedent note of 20 to 4000 characters
  **(proposed)**: the problem and the fix in general terms. Problems: an officer who may resolve.
  Questions: one who may approve.
- The note is a separate text, never a copy of a report or filled in from one. The officer confirms
  that it names no person, address or contact detail before it is indexed.
- It joins the knowledge pool under its department, and is shown as a precedent, not an SOP.
- A dispute retires the case's precedent. An admin may retire any precedent.
- A note that contains a phone number or email address, or repeats 8 words in a row from a report on
  the case, is refused. A case has one precedent at a time; to change it, an admin retires it first.
- Citizens do not see precedents.

## 9. Privacy and security

- Citizens see only their own report text, photo, location and contact details, the case's status,
  and the approved resolution. Never another reporter's data, an unapproved draft or an officer's
  email.
- Every change to a case or document records who did it and when.
- After signing in, a user sees a dashboard with counts of the cases they may see, and a menu of the
  screens their role has.
- A user can sign out on all devices at once. Too many requests in a minute are refused.
- Sign-in is with Google, or with an email and password for accounts made by the operator, and
  needs a verified email. Admins, department heads and the
  commissioner also need an authenticator app code, asked after signing in. It lasts for that
  sign-in, at most 12 hours. Five wrong codes in a row wait 15 minutes.
- Staff (every role except citizen) are signed out when the browser closes or after 30 minutes
  without activity.
- Every role change records who made it, for whom, and when.
- Phone numbers and email addresses are removed from text before it goes to an AI provider.
  Citizen text never enters the knowledge pool; a precedent note is the officer's own wording.
- Photos are stripped of location and all other metadata. A photo is seen by those who see its
  report.
- Files are uploaded straight to storage with an address that expires in 10 minutes.
- The free AI service may keep and human-review what it receives. Only public documents and
  confirmed precedent notes go to it from the knowledge pool, and complaints and questions used
  with it are made-up demonstration data. AI can be switched off; cases then work without it and
  new documents and precedents wait in the queue.

## 10. Not in the first version

Self sign-up or password reset for email accounts, several municipalities, mobile apps, email or SMS, OCR of scanned documents, a trained prediction model.
