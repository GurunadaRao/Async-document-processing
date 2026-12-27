"""Our own authenticator codes, so staff need no paid sign-in upgrade."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE totp_secrets ("
        "uid text PRIMARY KEY, "
        "secret bytea NOT NULL, "
        "confirmed_at timestamptz, "
        "last_step bigint NOT NULL DEFAULT 0, "
        "failures smallint NOT NULL DEFAULT 0, "
        "locked_until timestamptz)"
    )
    op.execute(
        "CREATE TABLE totp_sessions ("
        "uid text NOT NULL REFERENCES totp_secrets (uid) ON DELETE CASCADE, "
        "signed_in_at timestamptz NOT NULL, "
        "verified_at timestamptz NOT NULL, "
        "PRIMARY KEY (uid, signed_in_at))"
    )


def downgrade() -> None:
    op.execute("DROP TABLE totp_sessions")
    op.execute("DROP TABLE totp_secrets")
