export type Kind = "submitted" | "started" | "resolved" | "disputed" | "assigned" | "escalated";
export type Notice = {
  id: number;
  kind: Kind;
  case_id: string;
  tracking_id: string;
  created_at: string;
  read_at: string | null;
};
export type NoticePage = { items: Notice[]; next_cursor: string | null; unread: number };

export const NOTICE: Record<Kind, string> = {
  submitted: "Your report was received",
  started: "Work has started",
  resolved: "Resolved",
  disputed: "The resolution was disputed",
  assigned: "Assigned to your department",
  escalated: "Escalated to you",
};
