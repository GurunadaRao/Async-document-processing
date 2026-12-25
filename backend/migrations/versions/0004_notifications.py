"""Milestone 4b: notifications and push devices. Generated from docs/db/schema.sql."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

UPGRADE = (
    """
CREATE TABLE device_tokens (
    token        text        PRIMARY KEY,
    uid          text        NOT NULL,
    last_seen_at timestamptz NOT NULL DEFAULT now()
)
    """,
    """
CREATE INDEX device_tokens_uid ON device_tokens (uid)
    """,
    """
CREATE TABLE notifications (
    id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uid           text        NOT NULL,
    case_id       uuid        NOT NULL REFERENCES cases (id),
    kind          text        NOT NULL CHECK (kind IN
        ('submitted', 'started', 'resolved', 'disputed', 'escalated', 'assigned')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    read_at       timestamptz,
    pushed_at     timestamptz,
    push_attempts smallint    NOT NULL DEFAULT 0,
    push_after    timestamptz NOT NULL DEFAULT now()
)
    """,
    """
CREATE INDEX notifications_user ON notifications (uid, id DESC)
    """,
    """
CREATE INDEX notifications_unsent ON notifications (push_after) WHERE pushed_at IS NULL
    """,
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE notifications")
    op.execute("DROP TABLE device_tokens")
