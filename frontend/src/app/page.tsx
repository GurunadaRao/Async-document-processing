"use client";

import { SquarePen } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { CaseList } from "@/components/case-list";
import { Loading, PageHeader } from "@/components/ui/page";
import { api } from "@/lib/api";
import { STATUS_LABEL, type Status } from "@/lib/cases";
import { CASES_LABEL, ROLE_LABEL } from "@/lib/sections";
import { useSession } from "@/lib/session";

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

  return (
    <main>
      <PageHeader
        title="Dashboard"
        about={`${ROLE_LABEL[me.role]}${me.department ? ` · ${me.department}` : ""} · ${CASES_LABEL[me.scope]}`}
      >
        <Link href="/cases/new" className="btn">
          <SquarePen className="h-4 w-4" />
          Report a problem or ask a question
        </Link>
      </PageHeader>
      {error && <p role="alert">{error}</p>}
      {!summary && !error && <Loading rows={1} />}
      {summary && (
        <dl className="grid grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))] gap-3">
          {cards.map(([label, value]) => (
            <div key={label} className="card !p-4">
              <dt className="text-xs font-medium text-muted">{label}</dt>
              <dd className={`mt-1 text-3xl font-semibold tabular-nums ${value ? (tone[label] ?? "") : ""}`}>{value}</dd>
            </div>
          ))}
        </dl>
      )}
      <h2>Latest cases</h2>
      <CaseList empty="No cases yet." limit={5} />
    </main>
  );
}
