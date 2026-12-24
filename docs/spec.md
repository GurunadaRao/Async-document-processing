# Product specification

What V-MAX does. **(proposed)** marks a value the owner has not confirmed; build it as written
until they say otherwise.

## 1. Purpose

Citizens of one municipality report problems and ask questions. Officers act on them against a
deadline. Admins maintain a pool of official documents that helps officers answer.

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
| Rate a resolved case | own | own | own | own | own | own |
| Manage documents | | | | | | yes |

"own" means the user has a report on the case; anyone may view and rate their own case
**(proposed)**. Admins have no access to other people's cases. A department role without a
department has only the rights any reporter has on their own cases. An officer viewing their own
case outside their department gets the citizen view, and their list includes it.

Departments **(proposed placeholder)**: Water, Roads, Sanitation, Electricity, Other.
One fixed list, used everywhere.

## 3. Submitting

A report has: description (3 to 4000 characters), department category, type (`problem` or
`question`), ward, optional coordinates and, from milestone 8, a photo. The citizen picks the
category and type **(proposed)**; automatic triage may replace this later.

Each user may submit 10 reports in any 60 minutes **(proposed)**; the next is refused with 429. Tracking ID: `CMP-YYYYMMDD-XXXXXX`.

## 4. Case lifecycle

| From | To | Who | Effect |
|:--|:--|:--|:--|
| (new problem) | `open` | citizen | priority and deadline set |
| (new question) | `pending_approval` | citizen | 48 h deadline **(proposed)** |
| `open` | `in_progress` | officer who may resolve | |
| `open`, `in_progress` | `resolved` | officer who may resolve | resolution note required |
| `pending_approval` | `resolved` | officer who may approve | officer approves, edits or writes the answer |

Any other change is refused (409). Two officers acting at once: the first wins, the second gets
409. There is no reopening in the first version **(proposed)**. A reassigned case keeps its status
and deadline.

Priority and deadline, in wall-clock time from creation:

| Priority | Deadline |
|:--|:--|
| critical | 4 h |
| high | 12 h |
| medium (default) | 48 h |
| low | 72 h |

Until automatic triage exists every case is `medium`. Anyone who may resolve may change the priority
of an unresolved problem case, which recalculates the deadline from creation **(proposed)**. A
question's deadline does not depend on priority.

## 5. Escalation

Level 1 (department head) 60 minutes before the deadline; level 2 (commissioner) 60 minutes after
it **(proposed)**. Applies to unresolved problem cases. Each level happens once. Escalated and
overdue cases are marked in officer lists. In the first version there is no email or SMS; the case
page is the notification **(proposed)**.

## 6. Closing

All reporters see the resolution. Each reporter may rate it once, 1 to 5, with an optional comment.

## 7. Duplicate reports

A new report joins an unresolved case of the same department when it is within 250 m (same ward if
either lacks coordinates) and means the same thing. From 5 distinct reporters the priority rises
one level, once; a deadline only ever gets shorter. A commissioner can split a wrongly merged
report into its own case **(proposed)**.

## 8. Knowledge pool

- Admins upload PDF or DOCX files up to 10 MB **(proposed)**, preview the extracted text, list and
  retire them. A new upload may replace an older document.
- A document is live only after its whole ingestion succeeds. A retired or replaced document never
  appears in search.
- The same file cannot be live or queued twice.
- Officers see relevant passages with the source document on the case page.
- For questions, AI may draft an answer with citations. **No AI text reaches a citizen until an
  officer approves it.** A draft citing a retired document must be checked again before approval.

## 9. Privacy and security

- Citizens see only their own report text, photo, location and contact details, the case's status,
  and the approved resolution. Never another reporter's data, an unapproved draft or an officer's
  email.
- Every change to a case or document records who did it and when.
- Sign-in needs a verified email. Admins also need an authenticator app code.
- Phone numbers and email addresses are removed from text before it goes to an AI provider.
  Citizen text never enters the knowledge pool.
- Photos are stripped of location metadata.

## 10. Not in the first version

Several municipalities, mobile apps, email or SMS, reopening, OCR of scanned documents.
