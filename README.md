# V-MAX

Citizen grievance redressal for one municipality: citizens report, officers resolve against a
deadline, admins maintain a pool of official documents.

**Today:** Google sign-in and the access rules. No database or case features yet.

## Run

Needs Node 24, `uv`, and a Firebase project with Google sign-in enabled.
Copy `.env.example` to `.env` if you have none, and fill in every value.

Terminal 1:

```bash
cd backend
uv sync --frozen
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
cd ../frontend && npm run lint && npm run build
```

## Documents

[Specification](docs/spec.md) (what), [architecture](docs/design.md) (how),
[database](docs/database.md), [API](docs/api.md), [plan](docs/plan.md) (order).
