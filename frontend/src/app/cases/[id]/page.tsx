"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { departmentLabel, STATUS_LABEL, when, type CitizenCase, type Report, type StaffCase } from "@/lib/cases";
import { useSession } from "@/lib/session";

export default function CasePage() {
  const { auth } = useSession();
  const { id } = useParams<{ id: string }>();
  const [found, setFound] = useState<CitizenCase | StaffCase | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<CitizenCase | StaffCase>(auth, `/v1/cases/${encodeURIComponent(id)}`)
      .then(setFound)
      .catch((e: Error) => setError(e.message));
  }, [auth, id]);

  return (
    <main>
      <p>
        <Link href="/">← Cases</Link>
      </p>
      {error && <p role="alert">{error}</p>}
      {!found && !error && <p>Loading…</p>}
      {found && <Details found={found} />}
    </main>
  );
}

function Details({ found }: { found: CitizenCase | StaffCase }) {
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
          {staff.overdue && <strong> · overdue</strong>} · {staff.report_count} report(s)
        </p>
      )}
      {found.resolution && (
        <>
          <h2>Resolution</h2>
          <p className="text">{found.resolution}</p>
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
        </article>
      ))}
      {staff && (
        <>
          <h2>History</h2>
          <ul>
            {staff.events.map((event, index) => (
              <li key={index}>
                {event.action.replace("_", " ")} by {event.actor} · {when(event.created_at)}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}
