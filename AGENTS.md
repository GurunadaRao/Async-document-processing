# AGENTS.md

Read `docs/plan.md`, then the parts of `docs/spec.md` and `docs/design.md` your task needs.

**Which document wins:** spec for behaviour; design, `database.md` and `api.md` for
implementation; plan for order.
`docs/archive/` is history and never a requirement.

## Rules

1. Keep it small: no new service without a recorded decision.
2. Every case and document route asks the policy module (`app/policy.py`; `app/domain/policy.py`
   from milestone 2). Routes never compare roles themselves.
3. Citizens get their own response models (spec section 9).
4. Render user and AI text through React. No `dangerouslySetInnerHTML`.
5. No static admin or API tokens. Identity comes from a verified Firebase token.
6. No secrets in code, tests or docs. The throwaway local and CI database password is the one
   exception.
7. Dependencies change together with their lockfile.
8. Record decisions in `docs/design.md` section 10, and update the spec in the same change when
   behaviour changes.
9. Follow the layers in `docs/design.md` section 1.

`frontend/AGENTS.md` has Next.js rules.
