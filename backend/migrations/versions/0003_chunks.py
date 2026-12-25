"""Milestone A3: searchable passages. Generated from docs/db/schema.sql."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE chunks (
    id              bigint  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id     uuid    NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    position        integer NOT NULL CHECK (position >= 0),
    page            integer CHECK (page >= 1),
    text            text    NOT NULL,
    embedding       vector(768) NOT NULL,  -- gemini-embedding-2 with output_dimensionality 768
    embedding_model text    NOT NULL,
    UNIQUE (document_id, position)
)
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE chunks")
