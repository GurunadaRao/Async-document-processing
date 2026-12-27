"use client";

import { CaseList } from "@/components/case-list";
import { PageHeader } from "@/components/ui/page";

export default function Escalations() {
  return (
    <main>
      <PageHeader title="Escalations" about="Unresolved cases that are close to or past their deadline and have been escalated." />
      <CaseList filter="escalated=true" empty="No case is escalated." />
    </main>
  );
}
