# Context Files

These exist so that a person or an agent can start work without reading 1,157
lines of design plus six review reports. Each one is short and points at the
authoritative source rather than restating it.

## Reading order

| # | File | Read it when |
|:--|:--|:--|
| 1 | [`project-brief.md`](project-brief.md) | first contact with the repository |
| 2 | [`architecture.md`](architecture.md) | you need the components, stores, or timing budget |
| 3 | [`domain-model.md`](domain-model.md) | you are touching jobs, attempts, chunks, or leases |
| 4 | [`decisions.md`](decisions.md) | before writing schema or state-machine code |
| 5 | [`conventions.md`](conventions.md) | before your first commit |
| 6 | [`status.md`](status.md) | to know what exists and what is next |

## Authority

When these files disagree with the design document, the design document wins.
When the design document disagrees with itself, the disagreement is a blocker in
[`../reviews/review-summary.md`](../reviews/review-summary.md) and must be
resolved there, not worked around in code.

These files are summaries. They carry no independent authority.
