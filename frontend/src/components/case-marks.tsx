/** At-risk, escalated and overdue marks. Only staff items carry these fields. */
export function CaseMarks(props: { atRisk?: boolean; overdue?: boolean; level?: number }) {
  return (
    <>
      {props.atRisk && <strong> · at risk</strong>}
      {props.overdue && <strong> · overdue</strong>}
      {!!props.level && <strong> · escalated to {props.level === 1 ? "department head" : "commissioner"}</strong>}
    </>
  );
}
