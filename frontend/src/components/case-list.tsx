"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { CaseMarks } from "@/components/case-marks";
import { PriorityBadge, StatusBadge } from "@/components/ui/badge";
import { Empty, Loading } from "@/components/ui/page";
import { api } from "@/lib/api";
import { ago, departmentLabel, when, type ListItem } from "@/lib/cases";
import { useSession } from "@/lib/session";

type Page = { items: ListItem[]; next_cursor: string | null };

/** `filter` is the query string that picks the cases. Give the list a key of it. */
type Props = { filter?: string; empty: string; limit?: number; action?: ReactNode };

export function CaseList({ filter = "", empty, limit, action }: Props) {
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
  if (!items.length) return <Empty action={action}>{empty}</Empty>;
  return (
    <>
      <ul className="cases">
        {items.map((item) => (
          <li key={item.id} className="linked flex flex-col items-start gap-2 sm:flex-row sm:gap-4">
            {/* What was said leads; the number and place follow. */}
            <div className="min-w-0 sm:flex-1">
              <Link href={`/cases/${item.id}`} className="stretch line-clamp-2 font-medium text-ink hover:no-underline">
                {item.excerpt}
              </Link>
              <p className="!my-1 flex flex-wrap items-center gap-x-2 text-xs text-muted">
                <span className="font-mono">{item.tracking_id}</span>
                <span aria-hidden="true">·</span>
                <span>{departmentLabel(item.department)}</span>
                <span aria-hidden="true">·</span>
                <span>{item.ward}</span>
                <span aria-hidden="true">·</span>
                <time dateTime={item.created_at} title={when(item.created_at)}>
                  {ago(item.created_at)}
                </time>
                {item.deadline_at && <span>· due {when(item.deadline_at)}</span>}
                {item.report_count !== undefined && <span>· {item.report_count} report(s)</span>}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <CaseMarks atRisk={item.at_risk} overdue={item.overdue} level={item.escalation_level} />
              {item.priority && <PriorityBadge priority={item.priority} />}
              <StatusBadge status={item.status} />
            </div>
          </li>
        ))}
      </ul>
      {next && !limit && <button onClick={() => setCursor(next)}>More</button>}
    </>
  );
}
