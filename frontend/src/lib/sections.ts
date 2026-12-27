/** What the API says about the signed-in user. The menu is built from `sections`. */
export type Section =
  | "dashboard"
  | "cases"
  | "new_case"
  | "approvals"
  | "escalations"
  | "documents"
  | "precedents"
  | "notifications"
  | "authenticator";

export type Me = {
  uid: string;
  email: string | null;
  role: keyof typeof ROLE_LABEL;
  department: string | null;
  scope: keyof typeof CASES_LABEL;
  sections: Section[];
};

export const ROLE_LABEL = {
  citizen: "Citizen",
  junior_officer: "Junior officer",
  dept_officer: "Officer",
  dept_head: "Department head",
  commissioner: "Commissioner",
  admin: "Administrator",
};

export const CASES_LABEL = {
  own: "My cases",
  department_and_own: "Department cases",
  all: "All cases",
};
