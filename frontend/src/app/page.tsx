"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CaseMarks } from "@/components/case-marks";
import { api } from "@/lib/api";
import { departmentLabel, STATUS_LABEL, when, type ListItem, type Status } from "@/lib/cases";
import { useSession } from "@/lib/session";

type Page = { items: ListItem[]; next_cursor: string | null };

export default function Home() {
  const [status, setStatus] = useState<Status | "">("");

  return (
    <main>
      <h1>Cases</h1>
      <p>
        <Link href="/cases/new">Report a problem or ask a question</Link>
      </p>
      <label>
        Status{" "}
        <select value={status} onChange={(e) => setStatus(e.target.value as Status | "")}>
          <option value="">All</option>
          {Object.entries(STATUS_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {/* A new filter starts a new list. */}
      <CaseList key={status} status={status} />
    </main>
  );
}

function CaseList({ status }: { status: Status | "" }) {
  const { auth } = useSession();
  const [cursor, setCursor] = useState("");
  const [pages, setPages] = useState<Record<string, Page>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    const query = new URLSearchParams();
    if (status) query.set("status", status);
    if (cursor) query.set("cursor", cursor);
    api<Page>(auth, `/v1/cases?${query}`)
      .then((page) => setPages((current) => ({ ...current, [cursor]: page })))
      .catch((e: Error) => setError(e.message));
  }, [auth, status, cursor]);

  const loaded = Object.values(pages);
  const items = loaded.flatMap((page) => page.items);
  const next = pages[cursor]?.next_cursor;

  if (error) return <p role="alert">{error}</p>;
  if (!loaded.length) return <p>Loading…</p>;
  if (!items.length) return <p>No cases yet.</p>;
  return (
    <>
      <ul className="cases">
        {items.map((item) => (
          <li key={item.id}>
            <Link href={`/cases/${item.id}`}>{item.tracking_id}</Link> · {STATUS_LABEL[item.status]} ·{" "}
            {departmentLabel(item.department)} · {item.ward}
            <br />
            {item.excerpt}
            {item.priority && item.deadline_at && (
              <>
                <br />
                {item.priority} priority · due {when(item.deadline_at)}
                <CaseMarks atRisk={item.at_risk} overdue={item.overdue} level={item.escalation_level} />
                {item.report_count !== undefined && ` · ${item.report_count} report(s)`}
              </>
            )}
          </li>
        ))}
      </ul>
      {next && <button onClick={() => setCursor(next)}>More</button>}
    </>
  );
}
