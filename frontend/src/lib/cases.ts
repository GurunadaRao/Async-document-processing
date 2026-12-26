export type Status = "open" | "in_progress" | "pending_approval" | "resolved";

export const STATUS_LABEL: Record<Status, string> = {
  open: "Open",
  in_progress: "In progress",
  pending_approval: "Waiting for an answer",
  resolved: "Resolved",
};

export const departmentLabel = (name: string) => (name === "Unassigned" ? "Not sure" : name);

export const when = (iso: string) => new Date(iso).toLocaleString();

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
