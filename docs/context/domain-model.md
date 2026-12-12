# Domain Model

Full detail: [`../designs/asynchronous-document-processing.md`](../designs/asynchronous-document-processing.md) §Data model.
Entity model and fencing decisions D1–D5 are recorded in [`decisions.md`](decisions.md).

## Entities

| Entity | Identity | Holds | Immutable? |
|:--|:--|:--|:--|
| `documents` | `id` UUID; `file_hash` SHA-256 UNIQUE | original filename, content type, size, S3 key | yes, content never changes |
| `jobs` | `id` UUID, the client-visible `job_id` | status, stage, monotonic `attempts` counter, `lease_epoch`, lease, timings, last error | no |
| `chunks` | `id` UUID; `(document_id, chunk_index)` UNIQUE | `job_id`, `lease_epoch`, content, token count, embedding `VECTOR(1536)`, `embed_model`, `tsv` | rewritten (delete-and-insert) by each successful fenced attempt |
| `audit_log` | `id` BIGSERIAL | action, job id, operator, reason, prior state | append-only |

## States

Five, and no others:

| State | Terminal | Leaves by |
|:--|:--|:--|
| `queued` | no | claim |
| `processing` | no | finish, fail, retry, lease expiry |
| `retrying` | no | claim after `next_retry_at` |
| `done` | yes | replay only |
| `failed` | yes | replay only |

The design never lists these in one place; that is blocker 17's sibling and the
reason Phase 3 starts with a transition table.

## Invariants

These are not style preferences. Breaking one is a correctness bug.

1. **One writer.** Only `app/services/job_state.py` writes `jobs.status`.
2. **Epoch fence.** Every terminal or state-changing write carries `lease_epoch`
   and affects zero rows if the row has moved on. A zero-row result is reported,
   not swallowed. `chunks` also carries `(job_id, lease_epoch)` and is written
   via delete-and-insert inside a transaction after verifying the job's epoch
   (D5).
3. **Lease-free non-active states.** Only `processing` rows carry a non-null
   `lease_expires_at`; every transition to `queued` or `retrying` clears
   `lease_expires_at = NULL` (D2).
4. **Publish-then-mark.** `dispatched_at` is set only after the broker confirms.
   A crash between publish and mark produces a duplicate, which is harmless; the
   reverse produces a lost job.
5. **Lease outlives the hard limit.** `lease_expires_at` must exceed the worker's
   hard time limit, or a healthy worker loses its own claim.
6. **A row is never orphaned.** Every state a row can reach has a selector in the
   reconciler that will move it if its owner dies: `reclaim_expired` transitions
   expired `processing` rows with `attempts < max_attempts` back to `queued` and
   publishes them (D3).
7. **No user-supplied object keys.** S3 keys are derived from ids, never from
   filenames.
8. **Replay is audited and fenced.** Replay increments `lease_epoch` (never
   resets), resets `attempts = 0`, and writes an `audit_log` row before
   returning 202 (D4).

## Glossary

| Term | Meaning here |
|:--|:--|
| attempt | one claim-and-run of a job, tracked via the monotonic `attempts` counter on `jobs` (D1) |
| claim | the atomic transition that gives a worker exclusive right to process a job |
| epoch | shorthand for `lease_epoch`, the fencing token |
| lease | the time window during which a claim is valid |
| fence | a write conditioned on the epoch, so a superseded worker cannot commit |
| outbox | the pattern of writing intent to the row, then publishing, then marking |
| reconciler | the component that repairs rows whose owner died |
