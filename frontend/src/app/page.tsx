"use client";

import { ArrowRight, CircleHelp, SquarePen, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { CaseList } from "@/components/case-list";
import { Loading, PageHeader } from "@/components/ui/page";
import { api } from "@/lib/api";
import { STATUS_LABEL, type Status } from "@/lib/cases";
import { CASES_LABEL, ROLE_LABEL } from "@/lib/sections";
import { useSession } from "@/lib/session";

const START = [
  { type: "problem", icon: TriangleAlert, title: "Report a problem", text: "Water, roads, sanitation, power and more." },
  { type: "question", icon: CircleHelp, title: "Ask a question", text: "About a service, a rule or how to apply." },
];

type Summary = { by_status: Partial<Record<Status, number>>; overdue: number | null; escalated: number | null };

export default function Dashboard() {
  const { auth, me } = useSession();
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Summary>(auth, "/v1/cases/summary")
      .then(setSummary)
      .catch((e: Error) => setError(e.message));
  }, [auth]);

  const by = summary?.by_status ?? {};
  const cards: [string, number][] = [
    ["Total", Object.values(by).reduce((sum, n) => sum + n, 0)],
    ...(Object.entries(STATUS_LABEL) as [Status, string][]).map(
      ([status, label]): [string, number] => [label, by[status] ?? 0],
    ),
  ];
  if (summary?.overdue != null) cards.push(["Overdue", summary.overdue]);
  if (summary?.escalated != null) cards.push(["Escalated", summary.escalated]);

  // A count that needs someone's attention stands out once it is above zero.
  const tone: Record<string, string> = { Overdue: "text-danger", Escalated: "text-danger" };

  const citizen = me.scope === "own";

  return (
    <main>
      <PageHeader
        title={citizen ? "Home" : "Dashboard"}
        about={
          citizen
            ? "Report a civic problem and follow it until it is fixed."
            : `${ROLE_LABEL[me.role]}${me.department ? ` · ${me.department}` : ""} · ${CASES_LABEL[me.scope]}`
        }
      >
        {!citizen && (
          <Link href="/cases/new" className="btn">
            <SquarePen className="h-4 w-4" />
            New complaint
          </Link>
        )}
      </PageHeader>
      {citizen && (
        <div className="mb-6 grid gap-3 sm:grid-cols-2">
          {START.map(({ type, icon: Icon, title, text }) => (
            <Link
              key={type}
              href={`/cases/new?type=${type}`}
              className="card group flex items-center gap-4 text-ink transition-colors hover:border-accent hover:no-underline"
            >
              <span className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-lg bg-sunken text-accent">
                <Icon className="h-5 w-5" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-base font-semibold">{title}</span>
                <span className="block text-muted">{text}</span>
              </span>
              <ArrowRight className="h-4 w-4 flex-shrink-0 text-muted transition-transform motion-safe:group-hover:translate-x-1" />
            </Link>
          ))}
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      {!summary && !error && <Loading rows={1} />}
      {summary && (
        // One strip with divided cells: the gap shows the line colour behind them.
        <dl className="grid grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))] gap-px overflow-hidden rounded-xl border border-line bg-line shadow-xs">
          {cards.map(([label, value]) => (
            <div key={label} className="bg-surface px-4 py-3">
              <dt className="text-xs font-medium text-muted">{label}</dt>
              <dd className={`mt-1 text-2xl font-semibold tabular-nums ${value ? (tone[label] ?? "") : ""}`}>{value}</dd>
            </div>
          ))}
        </dl>
      )}
      <div className="mt-8 flex items-baseline justify-between gap-3">
        <h2 className="!my-0">{citizen ? "Your latest cases" : "Latest cases"}</h2>
        <Link href="/cases">View all</Link>
      </div>
      <CaseList empty={citizen ? "Nothing reported yet. Your cases will show here." : "No cases yet."} limit={5} />
    </main>
  );
}
