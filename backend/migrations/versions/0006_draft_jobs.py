"""Milestone 7a: the draft queue. The table is generated from docs/db/schema.sql."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

STATEMENTS = (
    """
CREATE TABLE draft_jobs (
    case_id          uuid        PRIMARY KEY REFERENCES cases (id) ON DELETE CASCADE,
    status           text        NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'done', 'failed')),
    attempts         smallint    NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    lease_expires_at timestamptz,
    retry_after      timestamptz NOT NULL DEFAULT now(),
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT draft_lease_only_while_processing CHECK (
        (status = 'processing') = (lease_expires_at IS NOT NULL)
    )
)
""",
    """
CREATE INDEX draft_jobs_work ON draft_jobs (created_at) WHERE status IN ('queued', 'processing')
""",
    """
-- Questions already waiting get a draft too.
INSERT INTO draft_jobs (case_id)
SELECT id FROM cases WHERE status = 'pending_approval'
""",
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE draft_jobs")
