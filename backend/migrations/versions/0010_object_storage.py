"""Files move to object storage: documents point at it, reports may carry a photo."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Dropping the table would lose any file still in it.
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM document_files) THEN "
        "RAISE EXCEPTION 'document_files still holds files; move or delete them first'; "
        "END IF; END $$"
    )
    op.execute("ALTER TABLE documents ADD COLUMN storage_key text NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE documents ALTER COLUMN storage_key DROP DEFAULT")
    op.execute("ALTER TABLE case_reports ADD COLUMN photo_key text")
    op.execute("DROP TABLE document_files")


def downgrade() -> None:
    op.execute(
        "CREATE TABLE document_files ("
        "document_id uuid PRIMARY KEY REFERENCES documents (id) ON DELETE CASCADE, "
        "content bytea NOT NULL)"
    )
    op.execute("ALTER TABLE case_reports DROP COLUMN photo_key")
    op.execute("ALTER TABLE documents DROP COLUMN storage_key")
