"""Milestone 7b: report embeddings and each report's ward. Generated from docs/db/schema.sql."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

STATEMENTS = (
    """
ALTER TABLE case_reports ADD COLUMN ward text CHECK (char_length(ward) BETWEEN 1 AND 64)
""",
    """
UPDATE case_reports r SET ward = c.ward FROM cases c WHERE c.id = r.case_id
""",
    """
CREATE TABLE report_embeddings (
    report_id       uuid        PRIMARY KEY REFERENCES case_reports (id) ON DELETE CASCADE,
    embedding       vector(768) NOT NULL,
    embedding_model text        NOT NULL
)
""",
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE report_embeddings")
    op.execute("ALTER TABLE case_reports DROP COLUMN ward")
