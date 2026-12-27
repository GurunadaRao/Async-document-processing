import { Badge } from "@/components/ui/badge";

/** At-risk, escalated and overdue marks. Only staff items carry these fields. */
export function CaseMarks(props: { atRisk?: boolean; overdue?: boolean; level?: number }) {
  return (
    <>
      {props.atRisk && <Badge tone="warning">at risk</Badge>}
      {props.overdue && <Badge tone="danger">overdue</Badge>}
      {!!props.level && (
        <Badge tone="danger">escalated to {props.level === 1 ? "department head" : "commissioner"}</Badge>
      )}
    </>
  );
}
