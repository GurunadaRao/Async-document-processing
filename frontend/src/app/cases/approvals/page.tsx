"use client";

import { CaseList } from "@/components/case-list";
import { PageHeader } from "@/components/ui/page";

export default function Approvals() {
  return (
    <main>
      <PageHeader title="Answers to approve" about="Questions waiting for an answer. Open one to check the draft and send it." />
      <CaseList filter="status=pending_approval" empty="Nothing is waiting for an answer." />
    </main>
  );
}
