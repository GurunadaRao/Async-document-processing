"""Milestone 7d: precedent notes. Matches docs/db/schema.sql."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

STATEMENTS = (
    """
CREATE TABLE precedents (
    id               uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id          uuid        NOT NULL REFERENCES cases (id) ON DELETE CASCADE,
    department       text        NOT NULL,
    note             text        NOT NULL CHECK (char_length(note) BETWEEN 20 AND 4000),
    status           text        NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'ready', 'failed', 'retired')),
    attempts         smallint    NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    lease_expires_at timestamptz,
    retry_after      timestamptz NOT NULL DEFAULT now(),
    confirmed_by     text        NOT NULL,
    embedding        vector(768),
    embedding_model  text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT precedent_lease_only_while_processing CHECK (
        (status = 'processing') = (lease_expires_at IS NOT NULL)
    ),
    CONSTRAINT ready_has_embedding CHECK (status <> 'ready' OR embedding IS NOT NULL)
)
""",
    """
CREATE UNIQUE INDEX precedents_one_per_case ON precedents (case_id) WHERE status <> 'retired'
""",
    """
CREATE INDEX precedents_work ON precedents (created_at) WHERE status IN ('queued', 'processing')
""",
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE precedents")
