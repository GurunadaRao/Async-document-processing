"use client";

import { ArrowLeft, Check, CircleCheck, Copy, Star } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { CaseMarks } from "@/components/case-marks";
import { Badge, PriorityBadge, StatusBadge } from "@/components/ui/badge";
import { Loading, PageHeader } from "@/components/ui/page";
import { api } from "@/lib/api";
import { departmentLabel, when, type CitizenCase, type Report, type StaffCase } from "@/lib/cases";
import { useSession } from "@/lib/session";

export default function CasePage() {
  const { auth } = useSession();
  const { id } = useParams<{ id: string }>();
  const [found, setFound] = useState<CitizenCase | StaffCase | null>(null);
  const [error, setError] = useState("");

  const [version, setVersion] = useState(0);
  const [refused, setRefused] = useState("");
  // Set by the new-case screen. This page is only drawn in the browser, after sign-in.
  const [fresh] = useState(() => new URLSearchParams(window.location.search).has("new"));

  useEffect(() => {
    api<CitizenCase | StaffCase>(auth, `/v1/cases/${encodeURIComponent(id)}`)
      .then(setFound)
      .catch((e: Error) => setError(e.message));
  }, [auth, id, version]);

  // Reload after every attempt: a refusal usually means someone else changed the case.
  async function act(action: string, body?: object) {
    setRefused("");
    try {
      await api(auth, `/v1/cases/${encodeURIComponent(id)}/${action}`, {
        method: "POST",
        body: body && JSON.stringify(body),
      });
    } catch (e) {
      setRefused((e as Error).message);
    }
    setVersion((n) => n + 1);
  }

  return (
    <main className="!max-w-6xl">
      <nav aria-label="Breadcrumb" className="mb-4">
        <Link href="/cases" className="inline-flex items-center gap-1 text-muted">
          <ArrowLeft className="h-4 w-4" />
          Cases
        </Link>
      </nav>
      {error && <p role="alert">{error}</p>}
      {!found && !error && <Loading />}
      {refused && <p role="alert">{refused}</p>}
      {found && (
        <>
          <Header found={found} />
          {"my_reports" in found && (
            <>
              {fresh && (
                <p role="status" className="!mt-0 flex items-center gap-2 rounded-xl border border-line bg-surface px-4 py-3">
                  <CircleCheck className="h-5 w-5 flex-shrink-0 text-success" />
                  Sent. Keep the number {found.tracking_id} to follow it.
                </p>
              )}
              <Progress found={found} />
            </>
          )}
          <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
            <div className="flex min-w-0 flex-col gap-4">
              <Details found={found} act={act} />
              <Actions key={`${found.status} ${found.department}`} found={found} act={act} />
              {"allowed_actions" in found && found.allowed_actions.includes("passages") && (
                <Passages key={found.id} id={found.id} />
              )}
            </div>
            <Aside found={found} />
          </div>
        </>
      )}
    </main>
  );
}

type Act = (action: string, body?: object) => Promise<void>;

/** Shows what the server allows; it checks each call again. */
function Actions({ found, act }: { found: CitizenCase | StaffCase; act: Act }) {
  const [busy, setBusy] = useState(false);
  const allowed =
    "allowed_actions" in found
      ? found.allowed_actions
      : [
          ...(found.status === "resolved" && !found.my_rating ? ["rating"] : []),
          ...(found.can_dispute ? ["dispute"] : []),
        ];

  async function run(action: string, body?: object) {
    setBusy(true);
    await act(action, body);
    setBusy(false);
  }

  function send(action: string) {
    return (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      const form = Object.fromEntries(new FormData(event.currentTarget));
      if (action === "rating") run(action, { ...form, rating: Number(form.rating) });
      else if (action === "approve") run(action, { ...form, sources_rechecked: "sources_rechecked" in form });
      else if (action === "precedent") run(action, { note: form.note, confirmed: "confirmed" in form });
      else run(action, form);
    };
  }

  return (
    <>
      {allowed.includes("start") && (
        <p>
          <button className="btn" disabled={busy} onClick={() => run("start")}>
            Start work
          </button>
        </p>
      )}
      {"reports" in found && allowed.includes("resolve") && found.draft_answer && (
        <section className="card">
          <h2>Draft by AI</h2>
          <p>From the official documents. Check it before using any of it; nothing is sent from here.</p>
          <p className="text">{found.draft_answer}</p>
          {found.draft_stale && <p role="alert">A document this draft cites has been retired or replaced.</p>}
          <Sources found={found} />
        </section>
      )}
      {allowed.includes("resolve") && (
        <form className="card" onSubmit={send("resolve")}>
          <label>
            Resolution note (the reporter sees this)
            <textarea name="resolution" required maxLength={4000} rows={4} />
          </label>
          <button disabled={busy}>Resolve</button>
        </form>
      )}
      {"reports" in found && allowed.includes("approve") && (
        <Approve found={found} busy={busy} onSubmit={send("approve")} />
      )}
      {(allowed.includes("priority") || allowed.includes("reassign")) && (
        // Housekeeping sits side by side, below the work that finishes the case.
        <div className="grid gap-4 sm:grid-cols-2">
        {"priority" in found && allowed.includes("priority") && (
          <form className="card quiet" onSubmit={send("priority")}>
            <label>
              Priority
              <select name="priority" key={found.priority} defaultValue={found.priority}>
                {["critical", "high", "medium", "low"].map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <button disabled={busy}>Change priority</button>
          </form>
        )}
        {allowed.includes("reassign") && <Reassign current={found.department} busy={busy} onSubmit={send("reassign")} />}
        </div>
      )}
      {allowed.includes("precedent") && (
        <form className="card" onSubmit={send("precedent")}>
          <h2>Precedent note</h2>
          <label>
            What was done that would help next time. Write it in your own words: it is searched for later cases.
            <textarea name="note" required minLength={20} maxLength={4000} rows={4} />
          </label>
          <label>
            <input type="checkbox" name="confirmed" required /> It names no person, address or contact detail
          </label>
          <button disabled={busy}>Save as precedent</button>
        </form>
      )}
      {allowed.includes("rating") && <RatingForm busy={busy} onSubmit={send("rating")} />}
      {allowed.includes("dispute") && (
        // Closed until asked for, so it does not compete with rating a job well done.
        <details className="card">
          <summary>Not fixed? Reopen this case</summary>
          <form className="mt-4" onSubmit={send("dispute")}>
            <label>
              Say what is still wrong. A case can be reopened once.
              <textarea name="reason" required minLength={3} maxLength={1000} rows={3} />
            </label>
            <button disabled={busy}>Dispute the resolution</button>
          </form>
        </details>
      )}
    </>
  );
}

function RatingForm(props: { busy: boolean; onSubmit: (e: FormEvent<HTMLFormElement>) => void }) {
  const [rating, setRating] = useState(0);
  return (
    <form className="card" onSubmit={props.onSubmit}>
      <h2>How did we do?</h2>
      <fieldset className="mb-4">
        <legend className="sr-only">Rating</legend>
        <div className="flex gap-1">
          {[1, 2, 3, 4, 5].map((n) => (
            <label key={n} className="!mb-0 cursor-pointer rounded-md p-1 hover:bg-sunken has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent">
              <input type="radio" name="rating" value={n} required className="sr-only" onChange={() => setRating(n)} />
              <Star aria-hidden="true" className={`h-7 w-7 ${n <= rating ? "fill-accent text-accent" : "text-line-strong"}`} />
              <span className="sr-only">{n} of 5</span>
            </label>
          ))}
        </div>
      </fieldset>
      <label>
        Comment (optional)
        <textarea name="comment" maxLength={1000} rows={3} />
      </label>
      <button disabled={props.busy}>Send rating</button>
    </form>
  );
}

const NEXT_STEP = {
  open: "It is with the department. You get a notification when work starts.",
  in_progress: "Someone is working on it.",
  pending_approval: "An officer is checking the answer before it is sent to you.",
  resolved: "Read the resolution below.",
};

/** Where the case stands, for the person who reported it. */
function Progress({ found }: { found: CitizenCase }) {
  const question = found.type === "question";
  const steps = ["Received", question ? "Answer being prepared" : "Work in progress", question ? "Answered" : "Resolved"];
  const at = { open: 0, in_progress: 1, pending_approval: 1, resolved: 2 }[found.status];
  const done = (index: number) => index < at || found.status === "resolved";
  return (
    <section aria-label="Progress" className="card mb-4">
      <ol className="flex">
        {steps.map((name, index) => (
          <li key={name} aria-current={index === at ? "step" : undefined} className="flex-1 text-center">
            <span className="flex items-center">
              <span className={`h-0.5 flex-1 ${index === 0 ? "invisible" : ""} ${index <= at ? "bg-accent" : "bg-line"}`} />
              <span
                className={`flex h-7 w-7 items-center justify-center rounded-full border-2 text-xs font-semibold ${
                  done(index)
                    ? "border-accent bg-accent text-on-accent"
                    : index === at
                      ? "border-accent text-accent"
                      : "border-line-strong text-muted"
                }`}
              >
                {done(index) ? <Check className="h-4 w-4" /> : index + 1}
              </span>
              <span className={`h-0.5 flex-1 ${index === steps.length - 1 ? "invisible" : ""} ${index < at ? "bg-accent" : "bg-line"}`} />
            </span>
            <span className={`mt-2 block text-xs ${index === at ? "font-semibold" : "text-muted"}`}>
              {name}
              {done(index) && <span className="sr-only"> (done)</span>}
            </span>
          </li>
        ))}
      </ol>
      <p className="!mb-0 !mt-4 border-t border-line pt-3 text-muted">{NEXT_STEP[found.status]}</p>
    </section>
  );
}

function Sources({ found }: { found: StaffCase }) {
  return found.draft_citations?.map((source, index) => (
    <details key={index}>
      <summary>
        {source.filename}
        {source.page !== null && ` · page ${source.page}`}
      </summary>
      <p className="text">{source.text}</p>
    </details>
  ));
}

function Triage({ found }: { found: StaffCase }) {
  const triage = found.triage;
  if (!triage) return null;
  if (!triage.urgency) {
    const note = {
      waiting: "Waiting for AI triage.",
      failed: "AI triage failed; handle the case by hand.",
      done: "AI triage gave no usable answer; handle the case by hand.",
      skipped: "The case was resolved before AI triage reached it.",
    };
    return <p className="card text-muted">{note[triage.state]}</p>;
  }
  const suggested = triage.suggested_department;
  return (
    <section className="card">
      <h2>AI triage</h2>
      <p>
        Severity {triage.severity} · urgency {triage.urgency} ·{" "}
        {triage.route === "routine" ? "routine" : "needs a site visit"}
        {suggested && suggested !== found.department && <strong> · suggests {suggested}</strong>}
      </p>
      <p className="text">{triage.reason}</p>
    </section>
  );
}

const DRAFT_NOTE = {
  waiting: "A draft is being prepared. Reload to see it, or write the answer now.",
  none: "The documents do not answer this question. Write the answer yourself.",
  failed: "No draft could be made. Write the answer yourself.",
};

function Approve(props: { found: StaffCase; busy: boolean; onSubmit: (e: FormEvent<HTMLFormElement>) => void }) {
  const { draft_state: state, draft_answer: draft, draft_stale: stale } = props.found;
  return (
    <form className="card" onSubmit={props.onSubmit}>
      {state && state !== "ready" && <p>{DRAFT_NOTE[state]}</p>}
      {draft && (
        <>
          <h2>Draft by AI</h2>
          <p>Check it against its sources and edit it. The reporter sees only what you send.</p>
          <Sources found={props.found} />
        </>
      )}
      <label>
        Answer (the reporter sees this)
        {/* The key lets a draft that arrives after a reload fill an untouched box. */}
        <textarea key={draft ?? ""} name="answer" required maxLength={4000} rows={6} defaultValue={draft ?? ""} />
      </label>
      {stale && (
        <>
          <p role="alert">A document this draft cites has been retired or replaced.</p>
          <label>
            <input type="checkbox" name="sources_rechecked" required /> I checked the answer against current documents
          </label>
        </>
      )}
      <button disabled={props.busy}>Send answer</button>
    </form>
  );
}

type Passage = { document_id: string; filename: string; page: number | null; text: string };

/** Searched only when asked: it sends the report, without phone and email, to the AI provider. */
function Passages({ id }: { id: string }) {
  const { auth } = useSession();
  const [items, setItems] = useState<Passage[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function search() {
    setBusy(true);
    setError("");
    try {
      const body = await api<{ items: Passage[] }>(auth, `/v1/cases/${encodeURIComponent(id)}/passages`);
      setItems(body.items);
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <section className="card">
      <h2>Official documents</h2>
      <button disabled={busy} onClick={search}>
        {busy ? "Searching…" : "Show relevant passages"}
      </button>
      {error && <p role="alert">{error}</p>}
      {items && !items.length && <p>No live documents to search.</p>}
      {items?.map((item, index) => (
        <details key={index} open={index === 0}>
          <summary>
            {item.filename}
            {item.page !== null && ` · page ${item.page}`}
          </summary>
          <p className="text">{item.text}</p>
        </details>
      ))}
    </section>
  );
}

/** The address works for a few minutes, so it is asked for when wanted. */
function Photo({ caseId, reportId }: { caseId: string; reportId: string }) {
  const { auth } = useSession();
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");

  function show() {
    setError("");
    api<{ url: string }>(auth, `/v1/cases/${encodeURIComponent(caseId)}/reports/${encodeURIComponent(reportId)}/photo`)
      .then((body) => setUrl(body.url))
      .catch((e: Error) => setError(e.message));
  }

  return (
    <p>
      {url ? (
        // eslint-disable-next-line @next/next/no-img-element -- a short-lived address on another server
        <img src={url} alt="Photo sent with this report" className="photo" />
      ) : (
        <button onClick={show}>Show photo</button>
      )}
      {error && <span role="alert">{error}</span>}
    </p>
  );
}

function Reassign(props: { current: string; busy: boolean; onSubmit: (e: FormEvent<HTMLFormElement>) => void }) {
  const { auth } = useSession();
  const [departments, setDepartments] = useState<string[]>([]);

  useEffect(() => {
    api<{ items: string[] }>(auth, "/v1/departments")
      .then((body) => setDepartments(body.items))
      .catch(() => setDepartments([]));
  }, [auth]);

  return (
    <form className="card quiet" onSubmit={props.onSubmit}>
      <label>
        Department
        <select name="department" required defaultValue="">
          <option value="" disabled>
            Move to…
          </option>
          {departments
            .filter((name) => name !== props.current)
            .map((name) => (
              <option key={name}>{name}</option>
            ))}
        </select>
      </label>
      <button disabled={props.busy}>Reassign</button>
    </form>
  );
}

const PRECEDENT_NOTE = {
  queued: "Waiting to be added to search. Reload to check.",
  processing: "Being added to search. Reload to check.",
  ready: "Searched for later cases.",
  failed: "It could not be added to search. Write it again.",
};

function Header({ found }: { found: CitizenCase | StaffCase }) {
  const staff = "reports" in found ? found : null;
  return (
    <PageHeader
      title={<TrackingId value={found.tracking_id} />}
      about={`${found.type === "question" ? "Question" : "Problem"} · ${departmentLabel(found.department)} · ${found.ward}`}
    >
      <div className="flex flex-wrap items-center gap-2">
        {staff && <CaseMarks atRisk={staff.at_risk} overdue={staff.overdue} level={staff.escalation_level} />}
        <StatusBadge status={found.status} />
      </div>
    </PageHeader>
  );
}

function TrackingId({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="flex items-center gap-2">
      <span className="font-mono">{value}</span>
      <button
        type="button"
        aria-label={copied ? "Copied" : "Copy tracking number"}
        title="Copy tracking number"
        className="border-0 bg-transparent !px-2"
        onClick={() => navigator.clipboard.writeText(value).then(() => setCopied(true))}
      >
        {copied ? <Check className="h-4 w-4 text-success" /> : <Copy className="h-4 w-4 text-muted" />}
      </button>
    </span>
  );
}

function Details({ found, act }: { found: CitizenCase | StaffCase; act: Act }) {
  const staff = "reports" in found ? found : null;
  return (
    <>
      {staff?.dispute && (
        <section className="card !border-danger">
          <h2>Disputed</h2>
          <p className="text">{staff.dispute.reason}</p>
          <small>{when(staff.dispute.created_at)}</small>
        </section>
      )}
      {found.resolution && (
        <section className="card">
          <h2>Resolution</h2>
          <p className="text">{found.resolution}</p>
          {"my_rating" in found && found.my_rating && (
            <p className="text text-muted">
              Your rating: {found.my_rating.rating} of 5
              {found.my_rating.comment && ` · ${found.my_rating.comment}`}
            </p>
          )}
        </section>
      )}
      <section className="card">
        <h2>{staff ? "Reports" : "Your report"}</h2>
        {("reports" in found ? found.reports : found.my_reports).map((report: Report, index) => (
          <article key={index} className="border-t border-line py-3 first-of-type:border-t-0 first-of-type:pt-0">
            <p className="text !mt-0">{report.description}</p>
            <small>
              {when(report.created_at)}
              {report.latitude !== null && ` · ${report.latitude}, ${report.longitude}`}
            </small>
            {report.has_photo && <Photo caseId={found.id} reportId={report.id} />}
            {staff?.allowed_actions.includes("split") && (
              <p>
                <button onClick={() => act(`reports/${report.id}/split`)}>Split into its own case</button>
              </p>
            )}
          </article>
        ))}
      </section>
      {staff && <Triage found={staff} />}
      {staff?.precedent && (
        <section className="card">
          <h2>Precedent note</h2>
          <p className="text">{staff.precedent.note}</p>
          <small>{PRECEDENT_NOTE[staff.precedent.status]}</small>
        </section>
      )}
    </>
  );
}

/** The facts beside the case, and for staff what has happened to it. */
function Aside({ found }: { found: CitizenCase | StaffCase }) {
  const staff = "reports" in found ? found : null;
  return (
    <aside className="flex min-w-0 flex-col gap-4">
      <section className="card">
        <h2>Details</h2>
        <dl className="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-2">
          <dt className="text-muted">Department</dt>
          <dd>{departmentLabel(found.department)}</dd>
          <dt className="text-muted">Ward</dt>
          <dd>{found.ward}</dd>
          <dt className="text-muted">Created</dt>
          <dd>{when(found.created_at)}</dd>
          {staff && (
            <>
              <dt className="text-muted">Priority</dt>
              <dd>
                <PriorityBadge priority={staff.priority} />
              </dd>
              <dt className="text-muted">Due</dt>
              <dd>{when(staff.deadline_at)}</dd>
              <dt className="text-muted">Reports</dt>
              <dd>
                <Badge>{staff.report_count} report(s)</Badge>
              </dd>
            </>
          )}
        </dl>
      </section>
      {staff && (
        <section className="card">
          <h2>History</h2>
          <ol className="flex flex-col gap-3 border-l border-line-strong pl-4">
            {staff.events.map((event, index) => (
              <li key={index}>
                <span className="block font-medium first-letter:uppercase">
                  {event.action.replace("_", " ")}
                  {event.detail.level && ` to level ${event.detail.level}`}
                </span>
                <small>
                  by {event.actor} · {when(event.created_at)}
                </small>
              </li>
            ))}
          </ol>
        </section>
      )}
    </aside>
  );
}
