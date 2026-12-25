"""Milestone A2: documents and their files. Generated from docs/db/schema.sql."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE = (
    """
CREATE TABLE documents (
    id               uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    filename         text        NOT NULL CHECK (char_length(filename) BETWEEN 1 AND 255),
    content_type     text        NOT NULL CHECK (content_type IN (
        'application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document')),
    sha256           char(64)    NOT NULL,
    size_bytes       integer     NOT NULL CHECK (size_bytes BETWEEN 1 AND 10485760),
    status           text        NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'ready', 'failed', 'retired')),
    attempts         smallint    NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    lease_expires_at timestamptz,
    error            text,
    retry_after      timestamptz NOT NULL DEFAULT now(),
    replaces_id      uuid        REFERENCES documents (id),
    uploaded_by      text        NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT lease_only_while_processing CHECK (
        (status = 'processing') = (lease_expires_at IS NOT NULL)
    )
)
    """,
    """
CREATE UNIQUE INDEX documents_one_live_copy ON documents (sha256)
    WHERE status IN ('queued', 'processing', 'ready')
    """,
    """
CREATE UNIQUE INDEX documents_one_replacement ON documents (replaces_id)
    WHERE status IN ('queued', 'processing', 'ready')
    """,
    """
CREATE INDEX documents_work ON documents (created_at)
    WHERE status IN ('queued', 'processing')
    """,
    """
ALTER TABLE case_events
    ADD COLUMN document_id uuid REFERENCES documents (id),
    ADD CONSTRAINT one_subject CHECK (num_nonnulls(case_id, document_id) <= 1)
    """,
    """
CREATE TABLE document_files (
    document_id uuid  PRIMARY KEY REFERENCES documents (id) ON DELETE CASCADE,
    content     bytea NOT NULL
)
    """,
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    # Document events cannot be deleted row by row; without the column they stay as bare history.
    op.execute("ALTER TABLE case_events DROP CONSTRAINT one_subject, DROP COLUMN document_id")
    op.execute("DROP TABLE document_files")
    op.execute("DROP TABLE documents")
