"""Milestone 2: cases, events and staff. Generated from docs/db/schema.sql."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE = (
    """
CREATE EXTENSION IF NOT EXISTS vector
    """,
    """
CREATE TABLE cases (
    id               uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    tracking_id      text        NOT NULL UNIQUE,
    type             text        NOT NULL CHECK (type IN ('problem', 'question')),
    department       text        NOT NULL
        CHECK (department IN ('Water', 'Roads', 'Sanitation', 'Electricity', 'Other', 'Unassigned')),
    priority         text        NOT NULL DEFAULT 'medium'
        CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    status           text        NOT NULL,
    ward             text        NOT NULL CHECK (char_length(ward) BETWEEN 1 AND 64),
    deadline_at      timestamptz NOT NULL,
    clock_started_at timestamptz NOT NULL DEFAULT now(),  
    escalation_level smallint    NOT NULL DEFAULT 0 CHECK (escalation_level BETWEEN 0 AND 2),
    priority_boosted boolean     NOT NULL DEFAULT false,
    draft_answer     text,
    draft_citations  jsonb,
    resolution       text        CHECK (char_length(resolution) BETWEEN 1 AND 4000),
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    resolved_at      timestamptz,
    CONSTRAINT status_matches_type CHECK (
        (type = 'problem'  AND status IN ('open', 'in_progress', 'resolved')) OR
        (type = 'question' AND status IN ('pending_approval', 'resolved'))
    ),
    
    CONSTRAINT resolved_is_complete CHECK (
        (status = 'resolved') = (resolved_at IS NOT NULL)
        AND (status <> 'resolved' OR resolution IS NOT NULL)
    )
)
    """,
    """
CREATE INDEX cases_newest      ON cases (created_at DESC, id DESC)
    """,
    """
CREATE INDEX cases_department  ON cases (department, status, deadline_at)
    """,
    """
CREATE INDEX cases_due         ON cases (deadline_at)
    WHERE type = 'problem' AND status <> 'resolved'
    """,
    """
CREATE TABLE case_reports (
    id              uuid             PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id         uuid             NOT NULL REFERENCES cases (id),
    reporter_uid    text             NOT NULL,
    idempotency_key uuid             NOT NULL,
    description     text             NOT NULL CHECK (char_length(description) BETWEEN 3 AND 4000),
    latitude        double precision CHECK (latitude BETWEEN -90 AND 90),
    longitude       double precision CHECK (longitude BETWEEN -180 AND 180),
    created_at      timestamptz      NOT NULL DEFAULT now(),
    CONSTRAINT both_coordinates CHECK ((latitude IS NULL) = (longitude IS NULL)),
    CONSTRAINT one_submission_per_key UNIQUE (reporter_uid, idempotency_key)
)
    """,
    """
CREATE INDEX case_reports_case     ON case_reports (case_id, created_at)
    """,
    """
CREATE INDEX case_reports_reporter ON case_reports (reporter_uid, created_at)
    """,
    """
CREATE TABLE case_ratings (
    case_id      uuid        NOT NULL REFERENCES cases (id),
    reporter_uid text        NOT NULL,
    rating       smallint    NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment      text        CHECK (char_length(comment) <= 1000),
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (case_id, reporter_uid)
)
    """,
    """
CREATE TABLE case_disputes (
    case_id      uuid        PRIMARY KEY REFERENCES cases (id),  
    reporter_uid text        NOT NULL,
    reason       text        NOT NULL CHECK (char_length(reason) BETWEEN 3 AND 1000),
    created_at   timestamptz NOT NULL DEFAULT now()
)
    """,
    """
CREATE TABLE staff (
    uid        text PRIMARY KEY,
    role       text NOT NULL
        CHECK (role IN ('junior_officer', 'dept_officer', 'dept_head', 'commissioner', 'admin')),
    department text CHECK (department IN ('Water', 'Roads', 'Sanitation', 'Electricity', 'Other'))
)
    """,
    """
CREATE TABLE case_events (
    id         bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_id    uuid        REFERENCES cases (id),
    actor_uid  text        NOT NULL,
    action     text        NOT NULL,
    detail     jsonb       NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
)
    """,
    """
CREATE INDEX case_events_case ON case_events (case_id, id)
    """,
    """
CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append only', TG_TABLE_NAME;
END $$
    """,
    """
CREATE TRIGGER case_events_append_only
    BEFORE UPDATE OR DELETE ON case_events
    FOR EACH ROW EXECUTE FUNCTION refuse_change()
    """,
)

TABLES = ("cases", "case_reports", "case_ratings", "case_disputes", "staff", "case_events")


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP FUNCTION refuse_change")
    op.execute("DROP EXTENSION vector")
