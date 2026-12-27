"""Milestone 6: when each scheduled job last succeeded. Generated from docs/db/schema.sql."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE job_runs (
    name              text        PRIMARY KEY,
    last_succeeded_at timestamptz NOT NULL
)
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE job_runs")
