export type Status = "open" | "in_progress" | "pending_approval" | "resolved";

export const STATUS_LABEL: Record<Status, string> = {
  open: "Open",
  in_progress: "In progress",
  pending_approval: "Waiting for an answer",
  resolved: "Resolved",
};

export const departmentLabel = (name: string) => (name === "Unassigned" ? "Not sure" : name);

export const when = (iso: string) => new Date(iso).toLocaleString();

const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** "5 minutes ago" for the past week, the date before that. */
export function ago(iso: string) {
  const minutes = Math.round((new Date(iso).getTime() - Date.now()) / 60_000);
  if (Math.abs(minutes) < 60) return relative.format(minutes, "minute");
  if (Math.abs(minutes) < 24 * 60) return relative.format(Math.round(minutes / 60), "hour");
  if (Math.abs(minutes) < 7 * 24 * 60) return relative.format(Math.round(minutes / (24 * 60)), "day");
  return new Date(iso).toLocaleDateString();
}

export type Report = {
  id: string;
  has_photo: boolean;
  description: string;
  latitude: number | null;
  longitude: number | null;
  created_at: string;
};

type Summary = {
  id: string;
  tracking_id: string;
  type: "problem" | "question";
  department: string;
  status: Status;
  ward: string;
  created_at: string;
  resolution: string | null;
};

type StaffFields = {
  priority: string;
  deadline_at: string;
  overdue: boolean;
  at_risk: boolean;
  escalation_level: number;
  report_count: number;
};

export type ListItem = Summary & { excerpt: string } & Partial<StaffFields>;

export type Rating = { rating: number; comment: string | null };

export type CitizenCase = Summary & {
  my_reports: Report[];
  my_rating: Rating | null;
  can_dispute: boolean;
};

export type Citation = { document_id: string; filename: string; page: number | null; text: string };

export type StaffCase = Summary &
  StaffFields & {
    reports: Report[];
    events: { action: string; actor: string; detail: { level?: number }; created_at: string }[];
    allowed_actions: string[];
    // Filled only for those who may approve an answer.
    draft_answer: string | null;
    draft_citations: Citation[] | null;
    draft_state: "waiting" | "ready" | "none" | "failed" | null;
    draft_stale: boolean;
    triage: {
      state: "waiting" | "done" | "failed" | "skipped";
      suggested_department: string | null;
      route: "routine" | "site_visit" | null;
      urgency: string | null;
      reason: string | null;
      severity: number | null;
    } | null;
    dispute: { reason: string; created_at: string } | null;
    precedent: { note: string; status: "queued" | "processing" | "ready" | "failed" } | null;
  };
