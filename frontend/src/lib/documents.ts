export type DocumentStatus = "queued" | "processing" | "ready" | "failed" | "retired";

export const DOCUMENT_LABEL: Record<DocumentStatus, string> = {
  queued: "Waiting to be read",
  processing: "Being read",
  ready: "Live",
  failed: "Failed",
  retired: "Retired",
};
