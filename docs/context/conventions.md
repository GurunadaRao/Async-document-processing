# Conventions

Short version: match the surrounding code, keep the async boundary clean, and
never let a correctness rule depend on a caller remembering it.

## Python

- 3.12, full type annotations on public functions. `mypy` runs in CI.
- `ruff` for lint and format; line length 100; imports sorted by ruff.
- No `Any` in domain code. If a library forces one, wrap it at the boundary.
- Dataclasses or pydantic models for value objects; no bare dicts across module
  boundaries.

## Async

- One async SQLAlchemy engine, created once, disposed on shutdown.
- No blocking calls in the event loop: no `boto3` sync client, no `requests`, no
  `time.sleep`, no synchronous file I/O on a request path. Use `anyio.to_thread`
  or an async client where one exists.
- Sessions are per-request and per-task, never module-level globals.

## Database

- Every state-changing write goes through `app/services/job_state.py`.
- Every such write takes `lease_epoch` and returns a boolean. Callers must branch
  on that boolean; `_ = ...` is a defect.
- Transactions never span a network call to the broker. Publish after commit.
- Migrations are additive and reversible. A migration that cannot be downgraded
  must say so in its docstring and in the review record.

## Errors

- Typed exceptions for infrastructure (`StorageUnavailable`, `BrokerRejected`),
  never bare `Exception`.
- Classify once, at the worker boundary: `transient` or `permanent`. No other
  consumer decides retryability.
- Never retry a `permanent` classification. Encrypted PDFs do not become
  readable on attempt three.

## Tests

- A test that only asserts the happy path for a fenced write is not a test. Every
  transition test asserts both the accepted write and the stale-epoch rejection.
- Integration tests are marked `integration` and require the compose stack.
- Benchmarks are marked `benchmark` and record numbers; they do not assert
  thresholds that were never measured.
- No test may pass because a container happened to be absent.

## Dependencies

- Adding or removing a dependency means `pyproject.toml` and `uv.lock` in the same
  commit. A lockfile diff without a manifest diff is an incident.
- No dependency for something the standard library does adequately.

## Commits

`<area>: <imperative summary>` — for example `job_state: clear lease on retry`.
Body states the invariant the change protects, not the file it touched.

## Secrets

- `.env` only, never committed. `.env.example` carries names and placeholder
  values, never real ones.
- An empty token must reject a request, not disable auth.
