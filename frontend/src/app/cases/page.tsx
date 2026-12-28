"use client";

import { SquarePen } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { CaseList } from "@/components/case-list";
import { PageHeader } from "@/components/ui/page";
import { STATUS_LABEL } from "@/lib/cases";
import { CASES_LABEL } from "@/lib/sections";
import { useSession } from "@/lib/session";

export default function Cases() {
  const { me } = useSession();
  const [status, setStatus] = useState("");

  return (
    <main>
      <PageHeader title={CASES_LABEL[me.scope]}>
        <Link href="/cases/new" className="btn">
          <SquarePen className="h-4 w-4" />
          New complaint
        </Link>
      </PageHeader>
      <div role="group" aria-label="Status" className="flex flex-wrap gap-2">
        {[["", "All"], ...Object.entries(STATUS_LABEL)].map(([value, label]) => (
          <button key={value} type="button" className="choice" aria-pressed={status === value} onClick={() => setStatus(value)}>
            {label}
          </button>
        ))}
      </div>
      {/* A new filter starts a new list. */}
      <CaseList
        key={status}
        filter={status && `status=${status}`}
        empty={status ? "No cases with this status." : "No cases yet."}
      />
    </main>
  );
}
