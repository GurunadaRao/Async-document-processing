import type { ReactNode } from "react";
import { STATUS_LABEL, type Status } from "@/lib/cases";
import { DOCUMENT_LABEL, type DocumentStatus } from "@/lib/documents";

export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "accent";

/** Always carries words: colour alone never tells the reader anything. */
export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`badge tone-${tone}`}>{children}</span>;
}

const STATUS_TONE: Record<Status, Tone> = {
  open: "info",
  in_progress: "warning",
  pending_approval: "accent",
  resolved: "success",
};

export function StatusBadge({ status }: { status: Status }) {
  return <Badge tone={STATUS_TONE[status]}>{STATUS_LABEL[status]}</Badge>;
}

const PRIORITY_TONE: Record<string, Tone> = { critical: "danger", high: "warning", medium: "info" };

export function PriorityBadge({ priority }: { priority: string }) {
  return <Badge tone={PRIORITY_TONE[priority]}>{priority} priority</Badge>;
}

const DOCUMENT_TONE: Record<DocumentStatus, Tone> = {
  queued: "neutral",
  processing: "info",
  ready: "success",
  failed: "danger",
  retired: "neutral",
};

export function DocumentBadge({ status }: { status: DocumentStatus }) {
  return <Badge tone={DOCUMENT_TONE[status]}>{DOCUMENT_LABEL[status]}</Badge>;
}
