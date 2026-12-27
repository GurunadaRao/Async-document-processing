"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { CaseMarks } from "@/components/case-marks";
import { api } from "@/lib/api";
import { departmentLabel, STATUS_LABEL, when, type CitizenCase, type Report, type StaffCase } from "@/lib/cases";
import { useSession } from "@/lib/session";

export default function CasePage() {
  const { auth } = useSession();
  const { id } = useParams<{ id: string }>();
  const [found, setFound] = useState<CitizenCase | StaffCase | null>(null);
  const [error, setError] = useState("");

  const [version, setVersion] = useState(0);
  const [refused, setRefused] = useState("");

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
    <main>
      <p>
        <Link href="/">← Cases</Link>
      </p>
      {error && <p role="alert">{error}</p>}
      {!found && !error && <p>Loading…</p>}
      {refused && <p role="alert">{refused}</p>}
      {found && <Details found={found} act={act} />}
      {found && <Actions key={`${found.status} ${found.department}`} found={found} act={act} />}
      {found && "allowed_actions" in found && found.allowed_actions.includes("passages") && (
        <Passages key={found.id} id={found.id} />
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
          <button disabled={busy} onClick={() => run("start")}>
            Start work
          </button>
        </p>
      )}
      {"reports" in found && allowed.includes("resolve") && found.draft_answer && (
        <section>
          <h2>Draft by AI</h2>
          <p>From the official documents. Check it before using any of it; nothing is sent from here.</p>
          <p className="text">{found.draft_answer}</p>
          {found.draft_stale && <p role="alert">A document this draft cites has been retired or replaced.</p>}
          <Sources found={found} />
        </section>
      )}
      {allowed.includes("resolve") && (
        <form onSubmit={send("resolve")}>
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
      {"priority" in found && allowed.includes("priority") && (
        <form onSubmit={send("priority")}>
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
      {allowed.includes("precedent") && (
        <form onSubmit={send("precedent")}>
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
      {allowed.includes("dispute") && (
        <form onSubmit={send("dispute")}>
          <h2>Not fixed?</h2>
          <label>
            Say what is still wrong. The case reopens, once.
            <textarea name="reason" required minLength={3} maxLength={1000} rows={3} />
          </label>
          <button disabled={busy}>Dispute the resolution</button>
        </form>
      )}
      {allowed.includes("rating") && (
        <form onSubmit={send("rating")}>
          <h2>Rate the outcome</h2>
          <label>
            Rating
            <select name="rating" required defaultValue="">
              <option value="" disabled>
                Choose 1 to 5
              </option>
              {[5, 4, 3, 2, 1].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          <label>
            Comment (optional)
            <textarea name="comment" maxLength={1000} rows={3} />
          </label>
          <button disabled={busy}>Send rating</button>
        </form>
      )}
    </>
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
    return <p>{note[triage.state]}</p>;
  }
  const suggested = triage.suggested_department;
  return (
    <>
      <h2>AI triage</h2>
      <p>
        Severity {triage.severity} · urgency {triage.urgency} ·{" "}
        {triage.route === "routine" ? "routine" : "needs a site visit"}
        {suggested && suggested !== found.department && <strong> · suggests {suggested}</strong>}
      </p>
      <p className="text">{triage.reason}</p>
    </>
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
    <form onSubmit={props.onSubmit}>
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
    <section>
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
    <form onSubmit={props.onSubmit}>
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

function Details({ found, act }: { found: CitizenCase | StaffCase; act: Act }) {
  const staff = "reports" in found ? found : null;
  return (
    <>
      <h1>{found.tracking_id}</h1>
      <p>
        {found.type === "question" ? "Question" : "Problem"} · {STATUS_LABEL[found.status]} ·{" "}
        {departmentLabel(found.department)} · {found.ward} · {when(found.created_at)}
      </p>
      {staff && (
        <p>
          {staff.priority} priority · due {when(staff.deadline_at)}
          <CaseMarks atRisk={staff.at_risk} overdue={staff.overdue} level={staff.escalation_level} /> ·{" "}
          {staff.report_count} report(s)
        </p>
      )}
      {staff && <Triage found={staff} />}
      {staff?.dispute && (
        <>
          <h2>Disputed</h2>
          <p className="text">{staff.dispute.reason}</p>
          <small>{when(staff.dispute.created_at)}</small>
        </>
      )}
      {found.resolution && (
        <>
          <h2>Resolution</h2>
          <p className="text">{found.resolution}</p>
        </>
      )}
      {"my_rating" in found && found.my_rating && (
        <p className="text">
          Your rating: {found.my_rating.rating} of 5
          {found.my_rating.comment && ` · ${found.my_rating.comment}`}
        </p>
      )}
      {staff?.precedent && (
        <>
          <h2>Precedent note</h2>
          <p className="text">{staff.precedent.note}</p>
          <small>{PRECEDENT_NOTE[staff.precedent.status]}</small>
        </>
      )}
      <h2>{staff ? "Reports" : "Your report"}</h2>
      {("reports" in found ? found.reports : found.my_reports).map((report: Report, index) => (
        <article key={index}>
          <p className="text">{report.description}</p>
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
      {staff && (
        <>
          <h2>History</h2>
          <ul>
            {staff.events.map((event, index) => (
              <li key={index}>
                {event.action.replace("_", " ")}
                {event.detail.level && ` to level ${event.detail.level}`} by {event.actor} · {when(event.created_at)}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}
