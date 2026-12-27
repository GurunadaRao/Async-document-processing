"""Milestone 7c: the draft queue becomes the triage queue. Matches docs/db/schema.sql."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

_RENAMES = (
    "ALTER TABLE draft_jobs RENAME TO triage_runs",
    "ALTER INDEX draft_jobs_work RENAME TO triage_runs_work",
    "ALTER TABLE triage_runs RENAME CONSTRAINT draft_lease_only_while_processing "
    "TO triage_lease_only_while_processing",
)
_ADD = """
ALTER TABLE triage_runs
    ADD COLUMN classified_at        timestamptz,
    ADD COLUMN suggested_department text,
    ADD COLUMN routine              boolean,
    ADD COLUMN urgency              text CHECK (urgency IN ('low', 'medium', 'high', 'critical')),
    ADD COLUMN reason               text CHECK (char_length(reason) BETWEEN 1 AND 500)
"""


def upgrade() -> None:
    for statement in (*_RENAMES, _ADD):
        op.execute(statement)


def downgrade() -> None:
    op.execute(
        "ALTER TABLE triage_runs DROP COLUMN classified_at, DROP COLUMN suggested_department, "
        "DROP COLUMN routine, DROP COLUMN urgency, DROP COLUMN reason"
    )
    op.execute(
        "ALTER TABLE triage_runs RENAME CONSTRAINT triage_lease_only_while_processing "
        "TO draft_lease_only_while_processing"
    )
    op.execute("ALTER INDEX triage_runs_work RENAME TO draft_jobs_work")
    op.execute("ALTER TABLE triage_runs RENAME TO draft_jobs")
