"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CaseMarks } from "@/components/case-marks";
import { PriorityBadge, StatusBadge } from "@/components/ui/badge";
import { Empty, Loading } from "@/components/ui/page";
import { api } from "@/lib/api";
import { departmentLabel, when, type ListItem } from "@/lib/cases";
import { useSession } from "@/lib/session";

type Page = { items: ListItem[]; next_cursor: string | null };

/** `filter` is the query string that picks the cases. Give the list a key of it. */
export function CaseList({ filter = "", empty, limit }: { filter?: string; empty: string; limit?: number }) {
  const { auth } = useSession();
  const [cursor, setCursor] = useState("");
  const [pages, setPages] = useState<Record<string, Page>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    const query = new URLSearchParams(filter);
    if (limit) query.set("limit", String(limit));
    if (cursor) query.set("cursor", cursor);
    api<Page>(auth, `/v1/cases?${query}`)
      .then((page) => setPages((current) => ({ ...current, [cursor]: page })))
      .catch((e: Error) => setError(e.message));
  }, [auth, filter, limit, cursor]);

  const loaded = Object.values(pages);
  const items = loaded.flatMap((page) => page.items);
  const next = pages[cursor]?.next_cursor;

  if (error) return <p role="alert">{error}</p>;
  if (!loaded.length) return <Loading />;
  if (!items.length) return <Empty>{empty}</Empty>;
  return (
    <>
      <ul className="cases">
        {items.map((item) => (
          <li key={item.id} className="linked">
            <div className="flex flex-wrap items-center gap-2">
              <Link href={`/cases/${item.id}`} className="stretch mr-auto font-semibold text-ink">
                {item.tracking_id}
              </Link>
              <CaseMarks atRisk={item.at_risk} overdue={item.overdue} level={item.escalation_level} />
              <StatusBadge status={item.status} />
            </div>
            <p className="!my-2 line-clamp-2">{item.excerpt}</p>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
              {item.priority && <PriorityBadge priority={item.priority} />}
              <span>
                {departmentLabel(item.department)} · {item.ward}
              </span>
              {item.deadline_at && <span>due {when(item.deadline_at)}</span>}
              {item.report_count !== undefined && <span>{item.report_count} report(s)</span>}
            </div>
          </li>
        ))}
      </ul>
      {next && !limit && <button onClick={() => setCursor(next)}>More</button>}
    </>
  );
}
