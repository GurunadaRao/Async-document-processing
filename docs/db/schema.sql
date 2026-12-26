-- V-MAX reference schema (PostgreSQL 17 + pgvector). Alembic migrations follow this file.
-- Explained in docs/database.md. Sections are marked with the milestone that creates them.

CREATE EXTENSION IF NOT EXISTS vector;

-- ============ Milestone 2: cases ============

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
    clock_started_at timestamptz NOT NULL DEFAULT now(),  -- deadlines count from here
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
    -- A disputed case keeps the earlier resolution text but loses resolved_at.
    CONSTRAINT resolved_is_complete CHECK (
        (status = 'resolved') = (resolved_at IS NOT NULL)
        AND (status <> 'resolved' OR resolution IS NOT NULL)
    )
);

CREATE INDEX cases_newest      ON cases (created_at DESC, id DESC);
CREATE INDEX cases_department  ON cases (department, status, deadline_at);
CREATE INDEX cases_due         ON cases (deadline_at)
    WHERE type = 'problem' AND status <> 'resolved';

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
);

CREATE INDEX case_reports_case     ON case_reports (case_id, created_at);
CREATE INDEX case_reports_reporter ON case_reports (reporter_uid, created_at);

CREATE TABLE case_ratings (
    case_id      uuid        NOT NULL REFERENCES cases (id),
    reporter_uid text        NOT NULL,
    rating       smallint    NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment      text        CHECK (char_length(comment) <= 1000),
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (case_id, reporter_uid)
);

CREATE TABLE case_disputes (
    case_id      uuid        PRIMARY KEY REFERENCES cases (id),  -- one dispute per case
    reporter_uid text        NOT NULL,
    reason       text        NOT NULL CHECK (char_length(reason) BETWEEN 3 AND 1000),
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Mirror of the Firebase role claims, written by set_role, to find who to notify.
-- Permissions are decided from the token, never from this table.
CREATE TABLE staff (
    uid        text PRIMARY KEY,
    role       text NOT NULL
        CHECK (role IN ('junior_officer', 'dept_officer', 'dept_head', 'commissioner', 'admin')),
    department text CHECK (department IN ('Water', 'Roads', 'Sanitation', 'Electricity', 'Other'))
);

CREATE TABLE totp_secrets (
    uid          text PRIMARY KEY,
    secret       bytea       NOT NULL, -- encrypted
    confirmed_at timestamptz,
    last_step    bigint      NOT NULL DEFAULT 0, -- a code works once
    failures     smallint    NOT NULL DEFAULT 0,
    locked_until timestamptz
);

CREATE TABLE totp_sessions (
    uid          text        NOT NULL REFERENCES totp_secrets (uid) ON DELETE CASCADE,
    signed_in_at timestamptz NOT NULL, -- the token's auth_time
    verified_at  timestamptz NOT NULL,
    PRIMARY KEY (uid, signed_in_at)
);

CREATE TABLE case_events (
    id         bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_id    uuid        REFERENCES cases (id),
    actor_uid  text        NOT NULL,
    action     text        NOT NULL,
    detail     jsonb       NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX case_events_case ON case_events (case_id, id);

CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append only', TG_TABLE_NAME;
END $$;

CREATE TRIGGER case_events_append_only
    BEFORE UPDATE OR DELETE ON case_events
    FOR EACH ROW EXECUTE FUNCTION refuse_change();

-- ============ Milestone 4b: notifications ============

CREATE TABLE device_tokens (
    token        text        PRIMARY KEY,
    uid          text        NOT NULL,
    last_seen_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX device_tokens_uid ON device_tokens (uid);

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
);
CREATE INDEX notifications_user ON notifications (uid, id DESC);
CREATE INDEX notifications_unsent ON notifications (push_after) WHERE pushed_at IS NULL;

-- ============ Milestone 6: scheduled jobs ============

CREATE TABLE job_runs (
    name              text        PRIMARY KEY,
    last_succeeded_at timestamptz NOT NULL
);

-- ============ Milestone A2: documents ============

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
);

CREATE UNIQUE INDEX documents_one_live_copy ON documents (sha256)
    WHERE status IN ('queued', 'processing', 'ready');
CREATE UNIQUE INDEX documents_one_replacement ON documents (replaces_id)
    WHERE status IN ('queued', 'processing', 'ready');
CREATE INDEX documents_work ON documents (created_at)
    WHERE status IN ('queued', 'processing');

ALTER TABLE case_events
    ADD COLUMN document_id uuid REFERENCES documents (id),
    ADD CONSTRAINT one_subject CHECK (num_nonnulls(case_id, document_id) <= 1);

CREATE TABLE document_files (
    document_id uuid  PRIMARY KEY REFERENCES documents (id) ON DELETE CASCADE,
    content     bytea NOT NULL
);

-- ============ Milestone A3: chunks ============

CREATE TABLE chunks (
    id              bigint  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id     uuid    NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    position        integer NOT NULL CHECK (position >= 0),
    page            integer CHECK (page >= 1),
    text            text    NOT NULL,
    embedding       vector(768) NOT NULL,  -- gemini-embedding-2 with output_dimensionality 768
    embedding_model text    NOT NULL,
    UNIQUE (document_id, position)
);


-- ============ Milestone 7a: draft queue ============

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
);

CREATE INDEX draft_jobs_work ON draft_jobs (created_at) WHERE status IN ('queued', 'processing');


-- ============ Milestone 7b: duplicates ============

ALTER TABLE case_reports ADD COLUMN ward text CHECK (char_length(ward) BETWEEN 1 AND 64);

UPDATE case_reports r SET ward = c.ward FROM cases c WHERE c.id = r.case_id;

CREATE TABLE report_embeddings (
    report_id       uuid        PRIMARY KEY REFERENCES case_reports (id) ON DELETE CASCADE,
    embedding       vector(768) NOT NULL,
    embedding_model text        NOT NULL
);

-- ============ Milestone 7c: triage ============

-- The draft queue becomes the triage queue.
ALTER TABLE draft_jobs RENAME TO triage_runs;
ALTER INDEX draft_jobs_work RENAME TO triage_runs_work;
ALTER TABLE triage_runs RENAME CONSTRAINT draft_lease_only_while_processing
    TO triage_lease_only_while_processing;

ALTER TABLE triage_runs
    ADD COLUMN classified_at        timestamptz,
    ADD COLUMN suggested_department text,
    ADD COLUMN routine              boolean,
    ADD COLUMN urgency              text CHECK (urgency IN ('low', 'medium', 'high', 'critical')),
    ADD COLUMN reason               text CHECK (char_length(reason) BETWEEN 1 AND 500);


-- ============ Milestone 7d: precedents ============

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
);

CREATE UNIQUE INDEX precedents_one_per_case ON precedents (case_id) WHERE status <> 'retired';

CREATE INDEX precedents_work ON precedents (created_at) WHERE status IN ('queued', 'processing');

-- ============ Milestone 8a: object storage ============

-- Files are in object storage; the database keeps their keys.
ALTER TABLE documents ADD COLUMN storage_key text NOT NULL;
ALTER TABLE case_reports ADD COLUMN photo_key text;
DROP TABLE document_files;
