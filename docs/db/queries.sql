-- V-MAX reference queries. Each is a prepared statement, so PostgreSQL checks it against the
-- schema. Repositories use these with bound parameters; never build SQL from strings.
-- "tx:" notes which statements share one transaction.

-- ---------- submit (tx: lock, count, insert case, insert report, insert event) ----------

-- Serialises one user's submissions so the hourly limit cannot be raced.
PREPARE lock_reporter (text) AS
SELECT pg_advisory_xact_lock(hashtextextended($1, 0));

PREPARE recent_report_count (text) AS
SELECT count(*) FROM case_reports
WHERE reporter_uid = $1 AND created_at > now() - interval '60 minutes';

PREPARE find_by_idempotency_key (text, uuid) AS
SELECT case_id FROM case_reports WHERE reporter_uid = $1 AND idempotency_key = $2;

PREPARE insert_case (text, text, text, text, text, timestamptz) AS
INSERT INTO cases (tracking_id, type, department, status, ward, deadline_at)
VALUES ($1, $2, $3, $4, $5, $6)
RETURNING *;

PREPARE insert_report (uuid, text, uuid, text, double precision, double precision) AS
INSERT INTO case_reports (case_id, reporter_uid, idempotency_key, description, latitude, longitude)
VALUES ($1, $2, $3, $4, $5, $6)
RETURNING *;

PREPARE insert_case_event (uuid, text, text, jsonb) AS
INSERT INTO case_events (case_id, actor_uid, action, detail) VALUES ($1, $2, $3, $4);

-- ---------- read ----------
-- Lists use keyset pagination: pass the last row's (created_at, id), or NULLs for page one.

-- Citizens: only cases they reported. $2 = status or NULL. The description shown is their own.
PREPARE list_own_cases (text, text, timestamptz, uuid, int) AS
SELECT c.id, c.tracking_id, c.type, c.department, c.status, c.ward, c.created_at,
       CASE WHEN c.status = 'resolved' THEN c.resolution END AS resolution,
       left(r.description, 80) AS excerpt
FROM cases c
JOIN LATERAL (
    SELECT description FROM case_reports
    WHERE case_id = c.id AND reporter_uid = $1
    ORDER BY created_at LIMIT 1
) r ON true
WHERE ($2::text IS NULL OR c.status = $2)
  AND ($3::timestamptz IS NULL OR (c.created_at, c.id) < ($3, $4))
ORDER BY c.created_at DESC, c.id DESC
LIMIT $5;

-- Staff. $1 = caller is the commissioner, $2 = caller's department, $3 = caller's uid.
-- A department role without a department must use list_own_cases. Rows with in_scope false are
-- the caller's own reports elsewhere: staff-only columns are NULL and the excerpt is their own.
PREPARE list_staff_cases (boolean, text, text, text, timestamptz, uuid, int) AS
SELECT c.id, c.tracking_id, c.type, c.department, c.status, c.ward, c.created_at,
       s.in_scope,
       CASE WHEN c.status = 'resolved' THEN c.resolution END AS resolution,
       CASE WHEN s.in_scope THEN c.priority END AS priority,
       CASE WHEN s.in_scope THEN c.deadline_at END AS deadline_at,
       CASE WHEN s.in_scope THEN c.escalation_level END AS escalation_level,
       CASE WHEN s.in_scope THEN c.status <> 'resolved' AND c.deadline_at < now() END AS overdue,
       CASE WHEN s.in_scope THEN n.report_count END AS report_count,
       left(CASE WHEN s.in_scope THEN n.first_description ELSE o.description END, 80) AS excerpt
FROM cases c
CROSS JOIN LATERAL (SELECT $1 OR coalesce(c.department = $2, false) AS in_scope) s
JOIN LATERAL (
    SELECT count(*) AS report_count,
           (array_agg(description ORDER BY created_at))[1] AS first_description
    FROM case_reports WHERE case_id = c.id
) n ON true
LEFT JOIN LATERAL (
    SELECT description FROM case_reports
    WHERE case_id = c.id AND reporter_uid = $3 ORDER BY created_at LIMIT 1
) o ON true
WHERE (s.in_scope OR o.description IS NOT NULL)
  AND ($4::text IS NULL OR c.status = $4)
  AND ($5::timestamptz IS NULL OR (c.created_at, c.id) < ($5, $6))
ORDER BY c.created_at DESC, c.id DESC
LIMIT $7;

PREPARE get_case (uuid) AS
SELECT * FROM cases WHERE id = $1;

PREPARE get_case_reports (uuid) AS
SELECT id, reporter_uid, description, latitude, longitude, created_at
FROM case_reports WHERE case_id = $1 ORDER BY created_at;

PREPARE get_case_events (uuid) AS
SELECT actor_uid, action, detail, created_at FROM case_events WHERE case_id = $1 ORDER BY id;

PREPARE get_own_rating (uuid, text) AS
SELECT rating, comment, created_at FROM case_ratings WHERE case_id = $1 AND reporter_uid = $2;

-- ---------- transitions (tx: one of these, then insert_case_event and notifications) ----------
-- Each rechecks what permission was decided on (department, priority) as well as the status.
-- Zero rows returned means the case changed underneath the caller: answer 409.

PREPARE start_case (uuid, text) AS
UPDATE cases SET status = 'in_progress', updated_at = now()
WHERE id = $1 AND status = 'open' AND department = $2
RETURNING *;

PREPARE resolve_case (uuid, text, text) AS
UPDATE cases SET status = 'resolved', resolution = $2, resolved_at = now(), updated_at = now()
WHERE id = $1 AND status IN ('open', 'in_progress') AND department = $3
RETURNING *;

PREPARE approve_answer (uuid, text, text) AS
UPDATE cases SET status = 'resolved', resolution = $2, resolved_at = now(), updated_at = now()
WHERE id = $1 AND status = 'pending_approval' AND department = $3
RETURNING *;

-- $3 = deadline computed from clock_started_at; $4 = priority the caller saw.
PREPARE set_priority (uuid, text, timestamptz, text, text) AS
UPDATE cases SET priority = $2, deadline_at = $3, updated_at = now()
WHERE id = $1 AND type = 'problem' AND status <> 'resolved' AND priority = $4 AND department = $5
RETURNING *;

PREPARE reassign_case (uuid, text, text) AS
UPDATE cases SET department = $2, updated_at = now()
WHERE id = $1 AND status <> 'resolved' AND department = $3 AND department <> $2
RETURNING *;

-- FOR SHARE makes a rating wait for a dispute in progress, then recheck the status.
PREPARE rate_case (uuid, text, smallint, text) AS
INSERT INTO case_ratings (case_id, reporter_uid, rating, comment)
SELECT c.id, $2, $3, $4 FROM cases c
WHERE c.id = $1 AND c.status = 'resolved'
  AND EXISTS (SELECT 1 FROM case_reports WHERE case_id = c.id AND reporter_uid = $2)
FOR SHARE OF c
ON CONFLICT (case_id, reporter_uid) DO NOTHING
RETURNING *;

-- ---------- duplicates (milestone 7b) ----------
-- Submit transaction: reporter lock, then this one, match, then lock the matched case.
PREPARE lock_matching (text) AS
SELECT pg_advisory_xact_lock(hashtextextended($1, 1));  -- $1 = type and department

-- Place and meaning are compared in domain/duplicates.py with each case's first report.
PREPARE duplicate_candidates (text, text, text) AS
SELECT c.id, r.ward, r.latitude, r.longitude, e.embedding
FROM cases c
JOIN LATERAL (
    SELECT id, ward, latitude, longitude FROM case_reports
    WHERE case_id = c.id ORDER BY created_at LIMIT 1
) r ON true
JOIN report_embeddings e ON e.report_id = r.id AND e.embedding_model = $3
WHERE c.type = $1 AND c.department = $2 AND c.status <> 'resolved';

-- No row: resolved meanwhile, so the report gets its own case.
PREPARE lock_unresolved (uuid) AS
SELECT id FROM cases WHERE id = $1 AND status <> 'resolved' FOR UPDATE;

PREPARE boost_priority (uuid, text, timestamptz) AS
UPDATE cases SET priority = $2, deadline_at = $3, priority_boosted = true, updated_at = now()
WHERE id = $1 AND type = 'problem' AND NOT priority_boosted
RETURNING id;

PREPARE move_report (uuid, uuid, uuid) AS
UPDATE case_reports SET case_id = $3 WHERE id = $1 AND case_id = $2;

-- ---------- escalation (tx: level 1, then level 2, then record the run) ----------
-- Each statement moves the case, logs it and notifies, so none can happen without the others.
-- Conditional on the previous level, so a repeated or overlapping run changes nothing.

-- Level 1 tells the department head, or the commissioner if the department has none.
PREPARE escalate_level_1 (timestamptz) AS
WITH moved AS (
    UPDATE cases SET escalation_level = 1, updated_at = now()
    WHERE type = 'problem' AND status <> 'resolved' AND escalation_level = 0
      AND deadline_at <= $1 + interval '60 minutes'
    RETURNING id, department
), logged AS (
    INSERT INTO case_events (case_id, actor_uid, action, detail)
    SELECT id, 'system', 'escalated', '{"level": 1}' FROM moved
)
INSERT INTO notifications (uid, case_id, kind)
SELECT s.uid, m.id, 'escalated' FROM moved m
JOIN staff s ON (s.role = 'dept_head' AND s.department = m.department)
    OR (s.role = 'commissioner' AND NOT EXISTS (
        SELECT 1 FROM staff h WHERE h.role = 'dept_head' AND h.department = m.department));

PREPARE escalate_level_2 (timestamptz) AS
WITH moved AS (
    UPDATE cases SET escalation_level = 2, updated_at = now()
    WHERE type = 'problem' AND status <> 'resolved' AND escalation_level = 1
      AND deadline_at <= $1 - interval '60 minutes'
    RETURNING id
), logged AS (
    INSERT INTO case_events (case_id, actor_uid, action, detail)
    SELECT id, 'system', 'escalated', '{"level": 2}' FROM moved
)
INSERT INTO notifications (uid, case_id, kind)
SELECT s.uid, m.id, 'escalated' FROM moved m JOIN staff s ON s.role = 'commissioner';

PREPARE record_job_run (text) AS
INSERT INTO job_runs (name, last_succeeded_at) VALUES ($1, now())
ON CONFLICT (name) DO UPDATE SET last_succeeded_at = excluded.last_succeeded_at;

-- ---------- documents ----------

PREPARE insert_document (text, text, text, int, text, uuid, text) AS
INSERT INTO documents (filename, content_type, sha256, size_bytes, storage_key, replaces_id,
                       uploaded_by)
VALUES ($1, $2, $3, $4, $5, $6, $7)
RETURNING *;

PREPARE insert_document_event (uuid, text, text) AS
INSERT INTO case_events (document_id, actor_uid, action) VALUES ($1, $2, $3);

PREPARE list_documents (timestamptz, uuid, int) AS
SELECT id, filename, status, attempts, error, size_bytes, replaces_id, created_at
FROM documents
WHERE $1::timestamptz IS NULL OR (created_at, id) < ($1, $2)
ORDER BY created_at DESC, id DESC
LIMIT $3;

-- Worker: give up on documents whose third attempt died.
PREPARE fail_exhausted AS
UPDATE documents
SET status = 'failed', lease_expires_at = NULL, error = 'attempts exhausted', updated_at = now()
WHERE status = 'processing' AND lease_expires_at < now() AND attempts >= 3;

-- Worker: claim one document. Its own transaction. Not run while AI_ENABLED=false.
PREPARE claim_document AS
UPDATE documents
SET status = 'processing', attempts = attempts + 1,
    lease_expires_at = now() + interval '15 minutes', updated_at = now()
WHERE id = (
    SELECT id FROM documents
    WHERE (status = 'queued' OR (status = 'processing' AND lease_expires_at < now()))
      AND attempts < 3 AND retry_after <= now()
    ORDER BY created_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
RETURNING id, attempts;

-- Between embedding batches.
PREPARE renew_lease (uuid, smallint) AS
UPDATE documents SET lease_expires_at = now() + interval '15 minutes'
WHERE id = $1 AND status = 'processing' AND attempts = $2
RETURNING id;

-- Provider rate limit: give the attempt back and wait.
PREPARE release_document (uuid, smallint) AS
UPDATE documents
SET status = 'queued', attempts = attempts - 1, lease_expires_at = NULL,
    retry_after = now() + interval '15 minutes', updated_at = now()
WHERE id = $1 AND status = 'processing' AND attempts = $2
RETURNING id;

-- Publish (tx: mark_ready first; if it returns no row, roll back. Then chunks, then retire).
PREPARE mark_ready (uuid, smallint) AS
UPDATE documents SET status = 'ready', lease_expires_at = NULL, error = NULL, updated_at = now()
WHERE id = $1 AND status = 'processing' AND attempts = $2
RETURNING replaces_id;

PREPARE delete_chunks (uuid) AS
DELETE FROM chunks WHERE document_id = $1;

PREPARE insert_chunk (uuid, int, int, text, vector, text) AS
INSERT INTO chunks (document_id, position, page, text, embedding, embedding_model)
VALUES ($1, $2, $3, $4, $5, $6);

-- A failed attempt goes back to the queue until the third.
PREPARE mark_attempt_failed (uuid, smallint, text) AS
UPDATE documents
SET status = CASE WHEN attempts >= 3 THEN 'failed' ELSE 'queued' END,
    lease_expires_at = NULL, error = $3, updated_at = now(),
    retry_after = now() + attempts * interval '5 minutes'
WHERE id = $1 AND status = 'processing' AND attempts = $2
RETURNING status;

PREPARE retire_document (uuid) AS
UPDATE documents SET status = 'retired', lease_expires_at = NULL, updated_at = now()
WHERE id = $1 AND status <> 'retired'
RETURNING id;

PREPARE retry_document (uuid) AS
UPDATE documents SET status = 'queued', attempts = 0, error = NULL, updated_at = now()
WHERE id = $1 AND status = 'failed'
RETURNING *;

PREPARE preview_chunks (uuid) AS
SELECT position, page, text FROM chunks WHERE document_id = $1 ORDER BY position;

-- ---------- retrieval ----------

PREPARE search_chunks (vector, text, int) AS
SELECT ch.id, ch.document_id, d.filename, ch.page, ch.text, ch.embedding <=> $1 AS distance
FROM chunks ch
JOIN documents d ON d.id = ch.document_id
WHERE d.status = 'ready' AND ch.embedding_model = $2
ORDER BY distance
LIMIT $3;

-- ---------- disputes (tx: dispute_case, insert_dispute, delete_ratings, event, notifications) ----------

-- $2 is the new deadline, computed by the domain layer. Zero rows: answer 409.
PREPARE dispute_case (uuid, timestamptz, text) AS
UPDATE cases c
SET status = 'open', resolved_at = NULL, deadline_at = $2, clock_started_at = now(),
    escalation_level = 1, updated_at = now()
WHERE c.id = $1 AND c.type = 'problem' AND c.status = 'resolved'
  AND c.resolved_at > now() - interval '7 days'
  AND EXISTS (SELECT 1 FROM case_reports WHERE case_id = c.id AND reporter_uid = $3)
  AND NOT EXISTS (SELECT 1 FROM case_disputes WHERE case_id = c.id)
RETURNING *;

PREPARE insert_dispute (uuid, text, text) AS
INSERT INTO case_disputes (case_id, reporter_uid, reason) VALUES ($1, $2, $3);

PREPARE delete_ratings (uuid) AS
DELETE FROM case_ratings WHERE case_id = $1;

-- ---------- notifications ----------
-- Rows are inserted in the same transaction as the change they announce.

PREPARE notify_reporters (uuid, text) AS
INSERT INTO notifications (uid, case_id, kind)
SELECT DISTINCT reporter_uid, case_id, $2 FROM case_reports WHERE case_id = $1;

-- The commissioner stands in when there is no head, which includes Unassigned cases.
PREPARE notify_department_head (uuid, text) AS
INSERT INTO notifications (uid, case_id, kind)
SELECT s.uid, c.id, $2 FROM cases c
JOIN staff s ON (s.role = 'dept_head' AND s.department = c.department)
    OR (s.role = 'commissioner' AND NOT EXISTS (
        SELECT 1 FROM staff h WHERE h.role = 'dept_head' AND h.department = c.department))
WHERE c.id = $1;

PREPARE notify_commissioner (uuid, text) AS
INSERT INTO notifications (uid, case_id, kind)
SELECT uid, $1, $2 FROM staff WHERE role = 'commissioner';

PREPARE upsert_staff (text, text, text) AS
INSERT INTO staff (uid, role, department) VALUES ($1, $2, $3)
ON CONFLICT (uid) DO UPDATE SET role = excluded.role, department = excluded.department;

PREPARE delete_staff (text) AS
DELETE FROM staff WHERE uid = $1;

PREPARE register_device (text, text) AS
INSERT INTO device_tokens (token, uid) VALUES ($1, $2)
ON CONFLICT (token) DO UPDATE SET uid = excluded.uid, last_seen_at = now();

PREPARE delete_device (text, text) AS
DELETE FROM device_tokens WHERE token = $1 AND uid = $2;

PREPARE devices_of (text) AS
SELECT token FROM device_tokens WHERE uid = $1;

PREPARE list_notifications (text, bigint, int) AS
SELECT n.id, n.kind, n.case_id, c.tracking_id, n.created_at, n.read_at
FROM notifications n JOIN cases c ON c.id = n.case_id
WHERE n.uid = $1 AND ($2::bigint IS NULL OR n.id < $2)
ORDER BY n.id DESC
LIMIT $3;

PREPARE mark_read (bigint, text) AS
UPDATE notifications SET read_at = coalesce(read_at, now()) WHERE id = $1 AND uid = $2
RETURNING id;

PREPARE drop_dead_token (text) AS
DELETE FROM device_tokens WHERE token = $1;

-- Worker: claim a batch to push. A crash leaves them to be retried after five minutes.
PREPARE claim_pushes (int) AS
UPDATE notifications
SET push_attempts = push_attempts + 1, push_after = now() + interval '5 minutes'
WHERE id IN (
    SELECT id FROM notifications
    WHERE pushed_at IS NULL AND push_attempts < 3 AND push_after <= now()
    ORDER BY id
    FOR UPDATE SKIP LOCKED
    LIMIT $1
)
RETURNING id, uid, case_id, kind;

PREPARE mark_pushed (bigint) AS
UPDATE notifications SET pushed_at = now() WHERE id = $1;

-- ---------- reads added by review ----------

PREPARE get_dispute (uuid) AS
SELECT reason, created_at FROM case_disputes WHERE case_id = $1;

PREPARE get_document (uuid) AS
SELECT id, filename, status, attempts, error, size_bytes, replaces_id, created_at
FROM documents WHERE id = $1;

-- ---------- triage and drafts (milestones 7a, 7c) ----------
-- queue_triage runs in the submit and split transactions. Release and fail follow the document
-- queries, on triage_runs.

PREPARE queue_triage (uuid) AS
INSERT INTO triage_runs (case_id) VALUES ($1) ON CONFLICT DO NOTHING;

PREPARE claim_triage AS
UPDATE triage_runs
SET status = 'processing', attempts = attempts + 1,
    lease_expires_at = now() + interval '15 minutes', updated_at = now()
WHERE case_id = (
    SELECT t.case_id FROM triage_runs t JOIN cases c ON c.id = t.case_id
    WHERE c.status <> 'resolved'
      AND (t.status = 'queued' OR (t.status = 'processing' AND t.lease_expires_at < now()))
      AND t.attempts < 3 AND t.retry_after <= now()
    ORDER BY t.created_at
    FOR UPDATE OF t SKIP LOCKED
    LIMIT 1
)
RETURNING case_id, attempts;

-- tx: lock_unresolved, then this; then priority, routing, events. No row: change nothing.
PREPARE save_classification (uuid, smallint, text, boolean, text, text) AS
UPDATE triage_runs
SET classified_at = now(), suggested_department = $3, routine = $4, urgency = $5, reason = $6,
    updated_at = now()
WHERE case_id = $1 AND status = 'processing' AND attempts = $2
RETURNING case_id;

-- tx: finish first; if it returns no row, save nothing.
PREPARE finish_triage (uuid, smallint) AS
UPDATE triage_runs SET status = 'done', lease_expires_at = NULL, updated_at = now()
WHERE case_id = $1 AND status = 'processing' AND attempts = $2
RETURNING case_id;

PREPARE save_draft (uuid, text, jsonb) AS
UPDATE cases SET draft_answer = $2, draft_citations = $3, updated_at = now()
WHERE id = $1 AND status <> 'resolved'
RETURNING id;

-- Run in the approve transaction: fewer rows than ids given means 409 stale_draft.
PREPARE lock_cited_documents (uuid[]) AS
SELECT id FROM documents WHERE id = ANY($1) AND status = 'ready' FOR SHARE;


-- ---------- precedents (milestone 7d) ----------
-- Claim, release, fail and publish follow the document queries, on precedents.

-- tx: retire a failed one, then this. No row: not resolved, or it already has one.
PREPARE add_precedent (uuid, text, text) AS
INSERT INTO precedents (case_id, department, note, confirmed_by)
SELECT c.id, c.department, $2, $3 FROM cases c
WHERE c.id = $1 AND c.status = 'resolved'
FOR SHARE OF c
ON CONFLICT (case_id) WHERE status <> 'retired' DO NOTHING
RETURNING *;

-- In the dispute transaction, and by an admin.
PREPARE retire_precedent (uuid) AS
UPDATE precedents SET status = 'retired', lease_expires_at = NULL, updated_at = now()
WHERE case_id = $1 AND status <> 'retired';

-- Authenticator codes: lock the row while a guess is judged.
PREPARE totp_enrolment (text) AS
SELECT secret, confirmed_at IS NOT NULL AS confirmed, last_step, failures, locked_until
FROM totp_secrets WHERE uid = $1 FOR UPDATE;

PREPARE totp_session (text, timestamptz, timestamptz) AS
SELECT 1 FROM totp_sessions WHERE uid = $1 AND signed_in_at = $2 AND verified_at > $3;
