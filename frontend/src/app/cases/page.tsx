"use client";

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
        <label className="!mb-0 flex items-center gap-2 text-muted">
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {Object.entries(STATUS_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </PageHeader>
      {/* A new filter starts a new list. */}
      <CaseList key={status} filter={status && `status=${status}`} empty="No cases yet." />
    </main>
  );
}
