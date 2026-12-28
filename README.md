# V-MAX

Citizen grievance redressal for one municipality: citizens report, officers resolve against a
deadline, admins maintain a pool of official documents.

**Today:** Google sign-in, access rules, the role command, and submitting, viewing, starting, resolving, answering, rating and disputing cases, changing
priority, reassigning departments and signing out idle staff. A report may carry a photo. Admins upload, replace and retire
documents; files go straight to object storage, and a worker reads them into searchable passages, and officers see the relevant ones on a case. An AI agent scores and routes new cases; questions and routine
problems get a cited draft that an officer checks. A report of a problem already open nearby joins that case,
and the commissioner can split it off. After resolving a case the officer can save a precedent note,
which is searched like a document for later cases. Users see their notifications on the website.
At-risk and late cases are marked for officers and escalated by a command.

## Setup

Needs Docker, Node 24, `uv`, and a Firebase project with Google sign-in enabled.

1. Copy `.env.example` to `.env`, or add its missing lines to yours, and fill them in.
2. Start the database and create the tables:

```bash
docker compose up -d --wait
cd backend
uv sync --frozen
uv run alembic upgrade head
```

Without Docker, `VMAX_DATABASE_URL` in `.env` may name a cloud PostgreSQL with `pgvector`, such as
Neon (`postgresql+asyncpg://…?ssl=require`). Use an empty database, and a second one for
`TEST_DATABASE_URL`: the tests empty it.

Files need an S3-compatible bucket: fill in the `S3_` lines, then allow the website to upload to
it with `uv run python -m app.setup_storage https://your.site`. Without a real bucket, run a local
stand-in in another terminal with `uv run moto_server -p 9000`, set
`S3_ENDPOINT_URL=http://127.0.0.1:9000`, `S3_REGION=us-east-1`, `S3_BUCKET=vmax` and any
non-empty keys, and add `--create http://localhost:3000` to the setup command. The stand-in
forgets its files when it stops.

3. Check the outside services. Each line says what is still missing:

```bash
uv run python -m app.check_setup
```

## Run

Terminal 1:

```bash
cd backend
uv run uvicorn app.main:app --reload
```

Terminal 2:

```bash
cd frontend
npm ci
npm run dev        # http://localhost:3000
```

For uploads and photos the pages must be allowed to reach storage: set `STORAGE_ORIGIN` in
`frontend/.env.local` if it is not `http://127.0.0.1:9000`. For browser push, set
`FIREBASE_MESSAGING_SENDER_ID` and `FIREBASE_VAPID_KEY` in `.env` (Firebase console, project
settings, Cloud Messaging), then use the button on the Notifications page.

Terminal 3, the worker: it reads uploaded documents, indexes precedent notes and
triages new cases (needs
`GEMINI_API_KEY`; only public documents and made-up complaints). If the model keeps answering
"busy", `GEMINI_DRAFT_MODEL` picks another one:

```bash
cd backend
uv run python -m app.worker
```

Escalate at-risk and late cases. Have the host's scheduler (cron, Task Scheduler) run it every 5
minutes; on a laptop, run it by hand:

```bash
cd backend
uv run python -m app.escalate
```

A host with no free worker or scheduler can set `RUN_JOBS_IN_API=true` instead: the API then does
both while it is awake (`docs/design.md` section 9).

Give a role, from `backend/`, to a user who has signed in once:

```bash
uv run python -m app.set_role EMAIL dept_officer --department Water
```

Roles: `citizen`, `junior_officer`, `dept_officer`, `dept_head`, `commissioner`, `admin`.

`admin`, `dept_head` and `commissioner` need an authenticator app first:

1. Once, from `backend/`: `uv run python -m app.totp_key` adds the key that encrypts the
   authenticator secrets. Restart the API.
2. The user signs in, opens **Authenticator app**, and enters the setup key in their app.
3. Give the role with `set_role`, as above. They are asked for a code at the next sign-in.

No Identity Platform upgrade is needed; the codes are V-MAX's own.

This works on the Auth emulator too.

## Try it without Firebase keys

The Auth emulator (needs Java and `firebase-tools`) stands in for Google sign-in. In a third
terminal, from the repository root:

```bash
firebase emulators:start --only auth --project demo-vmax
```

Start the API with these set, then the frontend as above. Use the same settings for `set_role`.

```bash
FIREBASE_PROJECT_ID=demo-vmax FIREBASE_CREDENTIALS_PATH= AUTH_EMULATOR_ENABLED=true \
FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 FIREBASE_WEB_API_KEY=fake \
FIREBASE_AUTH_DOMAIN=demo-vmax.firebaseapp.com FIREBASE_APP_ID=demo \
uv run uvicorn app.main:app --reload
```

## Check

```bash
cd backend && uv run ruff check . && uv run mypy app && uv run pytest
# database tests too: set TEST_DATABASE_URL=postgresql+asyncpg://vmax:vmax@127.0.0.1:5433/vmax_test
cd ../frontend && npm run lint && npm run build
```

## Search quality

From `backend/`, with `TEST_DATABASE_URL` and `GEMINI_API_KEY` set. It wipes the test database's
documents, and takes a folder of your own public files and a `questions.json` (see
`evaluation/retrieval.py`):

```bash
uv run python -m evaluation.retrieval [folder]
```

## Documents

[Specification](docs/spec.md) (what), [architecture](docs/design.md) (how),
[database](docs/database.md), [API](docs/api.md), [plan](docs/plan.md) (order).

## Sign-in tests

`cd backend && uv run pytest` checks token verification, including forged and expired tokens. Set
`TEST_DATABASE_URL` to include the database tests.

The end-to-end run needs Java and `firebase-tools`. From the repository root, with
`TEST_DATABASE_URL` set:

```bash
firebase emulators:exec --only auth --project demo-vmax "cd backend && uv run pytest tests/e2e"
```
