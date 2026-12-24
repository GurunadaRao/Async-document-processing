# V-MAX

Citizen grievance redressal for one municipality: citizens report, officers resolve against a
deadline, admins maintain a pool of official documents.

**Today:** Google sign-in code, access rules, role command and the case tables. No case features yet.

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

Give a role, from `backend/`, to a user who has signed in once:

```bash
uv run python -m app.set_role EMAIL dept_officer --department Water
```

Roles: `citizen`, `junior_officer`, `dept_officer`, `dept_head`, `commissioner`.

## Check

```bash
cd backend && uv run ruff check . && uv run mypy app && uv run pytest
# database tests too: set TEST_DATABASE_URL=postgresql+asyncpg://vmax:vmax@localhost:5433/vmax_test
cd ../frontend && npm run lint && npm run build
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
