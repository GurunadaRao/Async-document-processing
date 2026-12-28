"""Submit, list and view over HTTP against PostgreSQL, with a stand-in for Firebase."""

import asyncio
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine
from storage_fake import STORE

from app.adapters.case_repo import SqlCaseStore
from app.config import Settings
from app.domain.cases import CaseType, NewReport
from app.domain.errors import InvalidToken, SubmissionLimit
from app.domain.policy import User
from app.domain.session import VerifiedToken
from app.main import create_app
from app.services.submit_case import SubmitCase

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

# name -> (role, department)
PEOPLE = {
    "asha": (None, None),
    "ravi": (None, None),
    "water": ("dept_officer", "Water"),
    "junior": ("junior_officer", "Water"),
    "roads": ("dept_officer", "Roads"),
    "drifter": ("dept_officer", None),
    "chief": ("commissioner", None),
    "admin": ("admin", None),
}
STAFF_ONLY = {
    "priority", "deadline_at", "overdue", "at_risk", "escalation_level", "report_count", "reports",
    "events", "draft_answer", "draft_citations", "dispute", "allowed_actions",
    "precedent", "triage",
}  # fmt: skip


class NameVerifier:
    """The token is the person's name."""

    def verify(self, token: str) -> VerifiedToken:
        if token not in PEOPLE:
            raise InvalidToken
        role, department = PEOPLE[token]
        return VerifiedToken(
            uid=token,
            email=f"{token}@example.com",
            email_verified=True,
            provider="google.com",
            second_factor="totp",
            signed_in_at=datetime.now(UTC),
            role=role,
            department=department,
        )

    def revoke_sessions(self, uid: str) -> None:
        pass


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


async def _execute(sql: str) -> None:
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        await conn.execute(text(sql))
    await engine.dispose()


@pytest.fixture(scope="module", autouse=True)
def schema() -> None:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", URL)
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
def empty_tables() -> None:
    asyncio.run(_execute("TRUNCATE cases CASCADE"))


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def client(clock: Clock) -> Iterator[TestClient]:
    settings = Settings(_env_file=None, vmax_database_url=URL, auth_rate_limit_per_minute=1000)
    with TestClient(
        create_app(settings, verifier=NameVerifier(), clock=clock, storage=STORE)
    ) as client:
        yield client


def auth(who: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {who}"}


def report(**changes: Any) -> dict[str, Any]:
    base = {
        "type": "problem",
        "department": "Water",
        "ward": "Ward 4",
        "description": "Burst pipe on the main road",
    }
    return base | changes


def submit(client: TestClient, who: str, key: str | None = None, **changes: Any) -> Any:
    headers = auth(who) | {"Idempotency-Key": key or str(uuid.uuid4())}
    return client.post("/v1/cases", json=report(**changes), headers=headers)


def listed(client: TestClient, who: str, query: str = "") -> list[dict[str, Any]]:
    return client.get(f"/v1/cases{query}", headers=auth(who)).json()["items"]


def view(client: TestClient, who: str, case_id: str) -> Any:
    return client.get(f"/v1/cases/{case_id}", headers=auth(who))


def test_submit_returns_the_citizen_view(client: TestClient) -> None:
    response = submit(client, "asha", latitude=12.97, longitude=77.59)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "open" and body["merged"] is False
    assert body["tracking_id"].startswith("CMP-20261224-")
    assert body["my_reports"][0]["latitude"] == 12.97
    assert not STAFF_ONLY & body.keys()


def test_a_question_waits_for_approval(client: TestClient) -> None:
    assert submit(client, "asha", type="question").json()["status"] == "pending_approval"


def test_the_same_key_makes_one_case(client: TestClient) -> None:
    key = str(uuid.uuid4())
    first, again = submit(client, "asha", key), submit(client, "asha", key)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    assert len(listed(client, "asha")) == 1
    # Keys belong to one user.
    assert submit(client, "ravi", key).status_code == 201


def test_a_citizen_sees_only_their_own(client: TestClient) -> None:
    mine = submit(client, "asha").json()["id"]
    theirs = submit(client, "ravi").json()["id"]
    assert [c["id"] for c in listed(client, "asha")] == [mine]
    assert view(client, "asha", theirs).status_code == 404
    assert view(client, "asha", str(uuid.uuid4())).status_code == 404
    item = listed(client, "asha")[0]
    assert not STAFF_ONLY & item.keys()
    body = view(client, "asha", mine).json()
    assert not STAFF_ONLY & body.keys()


def test_admin_has_no_access_to_other_peoples_cases(client: TestClient) -> None:
    case = submit(client, "asha").json()["id"]
    assert listed(client, "admin") == []
    assert view(client, "admin", case).status_code == 404


@pytest.mark.parametrize("who", ["water", "junior", "chief"])
def test_staff_in_scope_get_the_staff_view_without_identity(client: TestClient, who: str) -> None:
    case = submit(client, "asha").json()["id"]
    body = view(client, who, case).json()
    assert body["priority"] == "medium" and body["report_count"] == 1
    assert body["events"] == [
        {"action": "submitted", "actor": "reporter", "detail": {},
         "created_at": body["created_at"]}
    ]  # fmt: skip
    assert "asha" not in view(client, who, case).text
    assert listed(client, who)[0]["priority"] == "medium"


def test_another_department_sees_nothing(client: TestClient) -> None:
    case = submit(client, "asha").json()["id"]
    for who in ("roads", "drifter"):
        assert listed(client, who) == []
        assert view(client, who, case).status_code == 404


def test_a_not_sure_case_is_for_the_commissioner_and_reporter(client: TestClient) -> None:
    case = submit(client, "asha", department="Unassigned").json()["id"]
    for who in ("asha", "chief"):
        assert view(client, who, case).status_code == 200
    for who in ("water", "junior", "roads", "admin", "ravi"):
        assert view(client, who, case).status_code == 404
        assert listed(client, who) == []


def test_an_officer_sees_their_department_and_own_reports(client: TestClient) -> None:
    in_department = submit(client, "asha").json()["id"]
    own_elsewhere = submit(client, "water", department="Roads", description="My own road").json()
    submit(client, "ravi", department="Roads")
    items = {c["id"]: c for c in listed(client, "water")}
    assert set(items) == {in_department, own_elsewhere["id"]}
    assert "priority" in items[in_department]
    outside = items[own_elsewhere["id"]]
    assert not STAFF_ONLY & outside.keys() and outside["excerpt"] == "My own road"
    assert not STAFF_ONLY & view(client, "water", outside["id"]).json().keys()


def test_overdue_follows_the_clock(client: TestClient, clock: Clock) -> None:
    case = submit(client, "asha").json()["id"]
    assert view(client, "water", case).json()["overdue"] is False
    clock.now += timedelta(hours=49)
    assert view(client, "water", case).json()["overdue"] is True
    assert listed(client, "water")[0]["overdue"] is True


def test_the_eleventh_report_in_an_hour_is_refused(client: TestClient, clock: Clock) -> None:
    key = str(uuid.uuid4())
    assert submit(client, "asha", key).status_code == 201
    for _ in range(9):
        clock.now += timedelta(minutes=1)
        assert submit(client, "asha").status_code == 201
    refused = submit(client, "asha")
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "rate_limited"
    assert refused.headers["Retry-After"] == str(51 * 60)
    assert submit(client, "asha", key).status_code == 200  # a repeat is not a new report
    assert submit(client, "ravi").status_code == 201
    clock.now += timedelta(minutes=51)
    assert submit(client, "asha").status_code == 201


@pytest.mark.anyio
async def test_parallel_submissions_cannot_pass_the_limit() -> None:
    engine = create_async_engine(URL)
    submit_case = SubmitCase(SqlCaseStore(engine), Clock())
    new = NewReport(CaseType.PROBLEM, "Water", "Ward 1", "Leak")
    results = await asyncio.gather(
        *(submit_case(User(uid="asha"), uuid.uuid4(), new) for _ in range(14)),
        return_exceptions=True,
    )
    await engine.dispose()
    assert sum(isinstance(r, SubmissionLimit) for r in results) == 4
    assert sum(not isinstance(r, BaseException) for r in results) == 10


def test_pages_and_status_filter(client: TestClient, clock: Clock) -> None:
    ids = []
    for n in range(3):
        ids.append(submit(client, "asha", type="question" if n == 1 else "problem").json()["id"])
    # Equal creation times: the id breaks the tie, so no row is skipped or repeated.
    seen: list[str] = []
    query = "?limit=1"
    for _ in range(4):
        page = client.get(f"/v1/cases{query}", headers=auth("asha")).json()
        seen += [c["id"] for c in page["items"]]
        if page["next_cursor"] is None:
            break
        query = f"?limit=1&cursor={page['next_cursor']}"
    assert sorted(seen) == sorted(ids)
    assert [c["id"] for c in listed(client, "chief", "?status=pending_approval")] == [ids[1]]


@pytest.mark.parametrize(
    "changes, field",
    [
        ({"description": "  a "}, "description"),
        ({"description": "x" * 4001}, "description"),
        ({"description": "bad \x00 byte"}, "description"),
        ({"ward": " "}, "ward"),
        ({"ward": "w" * 65}, "ward"),
        ({"department": "Parks"}, "department"),
        ({"latitude": 12.0}, "body"),
        ({"latitude": 91, "longitude": 0}, "latitude"),
        ({"reporter_uid": "ravi"}, "reporter_uid"),
    ],
)
def test_bad_fields_are_named(client: TestClient, changes: dict[str, Any], field: str) -> None:
    response = submit(client, "asha", **changes)
    assert response.status_code == 422
    assert field in response.json()["error"]["fields"]


def test_bad_requests(client: TestClient) -> None:
    headers = auth("asha") | {"Content-Type": "application/json"}
    malformed = client.post(
        "/v1/cases", content="{", headers=headers | {"Idempotency-Key": str(uuid.uuid4())}
    )
    assert malformed.status_code == 400
    assert client.post("/v1/cases", json=report(), headers=auth("asha")).status_code == 422
    assert client.get("/v1/cases?cursor=nonsense", headers=auth("asha")).status_code == 400
    assert client.get("/v1/cases?limit=101", headers=auth("asha")).status_code == 422
    assert client.get("/v1/cases").status_code == 401


def test_an_unreachable_database_is_503() -> None:
    nothing = make_url(URL).set(host="127.0.0.1", port=1)  # no server listens there
    settings = Settings(
        _env_file=None, vmax_database_url=nothing.render_as_string(hide_password=False)
    )
    with TestClient(create_app(settings, verifier=NameVerifier())) as client:
        response = client.get("/v1/cases", headers=auth("asha"))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "unavailable"


def test_readiness_follows_the_database() -> None:
    nothing = make_url(URL).set(host="127.0.0.1", port=1)
    for url, status in ((URL, 200), (nothing.render_as_string(hide_password=False), 503)):
        settings = Settings(_env_file=None, vmax_database_url=url)
        with TestClient(create_app(settings, verifier=NameVerifier())) as client:
            assert client.get("/healthz").status_code == 200
            assert client.get("/readyz").status_code == status


def test_counts_and_the_escalated_list_follow_the_scope(client: TestClient) -> None:
    case = submit(client, "asha").json()["id"]
    assert submit(client, "ravi").status_code == 201
    asyncio.run(_execute(f"UPDATE cases SET escalation_level = 1 WHERE id = '{case}'"))

    def counts(who: str) -> Any:
        return client.get("/v1/cases/summary", headers=auth(who)).json()

    assert counts("asha") == {"by_status": {"open": 1}, "overdue": None, "escalated": None}
    assert counts("chief") == {"by_status": {"open": 2}, "overdue": 0, "escalated": 1}
    assert [c["id"] for c in listed(client, "chief", "?escalated=true")] == [case]
    assert listed(client, "asha", "?escalated=true") == []
