"""Start, resolve, answer and rate: every transition, who may, and what is refused."""

import asyncio
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from test_cases import PEOPLE, URL, Clock, auth, submit, view

from app.adapters.case_repo import SqlCaseStore
from app.domain import lifecycle
from app.domain.errors import InvalidState
from app.domain.policy import Role, User
from app.services.act_on_case import ActOnCase

pytest_plugins = ["test_cases"]  # its database fixtures and client
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

PEOPLE |= {"head": ("dept_head", "Water")}


def act(client: TestClient, who: str, case_id: str, action: str, body: Any = None) -> Any:
    return client.post(f"/v1/cases/{case_id}/{action}", json=body, headers=auth(who))


def new_case(client: TestClient, **changes: Any) -> str:
    return str(submit(client, "asha", **changes).json()["id"])


def question(client: TestClient) -> str:
    return new_case(client, type="question")


def code(response: Any) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def test_start_then_resolve(client: TestClient) -> None:
    case = new_case(client)
    started = act(client, "water", case, "start")
    assert started.status_code == 200
    assert started.json()["status"] == "in_progress"
    assert started.json()["allowed_actions"] == ["resolve", "priority", "passages"]
    done = act(client, "head", case, "resolve", {"resolution": "  Pipe replaced "})
    assert done.json()["status"] == "resolved" and done.json()["resolution"] == "Pipe replaced"
    assert done.json()["overdue"] is False and done.json()["allowed_actions"] == ["precedent"]
    assert [(e["action"], e["actor"]) for e in done.json()["events"]] == [
        ("submitted", "reporter"), ("started", "officer"), ("resolved", "officer"),
    ]  # fmt: skip
    assert view(client, "asha", case).json()["resolution"] == "Pipe replaced"


def test_resolve_without_starting(client: TestClient) -> None:
    done = act(client, "chief", new_case(client), "resolve", {"resolution": "Fixed"})
    assert done.json()["status"] == "resolved"


@pytest.mark.parametrize("who", ["junior", "head", "chief"])
def test_approvers_answer_questions(client: TestClient, who: str) -> None:
    case = question(client)
    assert "approve" in view(client, who, case).json()["allowed_actions"]
    done = act(client, who, case, "approve", {"answer": "Mondays"})
    assert done.json()["status"] == "resolved" and done.json()["resolution"] == "Mondays"
    assert done.json()["events"][-1]["action"] == "approved"


@pytest.mark.parametrize(
    "who, expected",
    [
        ("water", ["start", "resolve", "priority", "passages"]),
        ("junior", []),
        ("head", ["start", "resolve", "priority", "passages"]),
        ("chief", ["start", "resolve", "priority", "reassign", "passages"]),
    ],
)
def test_allowed_actions_follow_the_role(client: TestClient, who: str, expected: list[str]) -> None:
    assert view(client, who, new_case(client)).json()["allowed_actions"] == expected


def test_refusals(client: TestClient) -> None:
    case, asked = new_case(client), question(client)
    note = {"resolution": "x"}
    # May view, may not act: 403. May not view: 404.
    for who, target, action, body in [
        ("asha", case, "start", None),
        ("junior", case, "start", None),
        ("junior", case, "resolve", note),
        ("water", asked, "approve", {"answer": "x"}),
        ("asha", asked, "approve", {"answer": "x"}),
    ]:
        assert code(act(client, who, target, action, body)) == (403, "forbidden"), (who, action)
    for who in ("roads", "ravi", "admin", "drifter"):
        assert code(act(client, who, case, "start")) == (404, "not_found"), who
        assert code(act(client, who, case, "rating", {"rating": 1})) == (404, "not_found")
    assert code(act(client, "water", str(uuid.uuid4()), "start")) == (404, "not_found")
    assert view(client, "water", case).json()["status"] == "open"


def test_wrong_status_is_409(client: TestClient) -> None:
    case, asked = new_case(client), question(client)
    assert code(act(client, "chief", case, "approve", {"answer": "x"})) == (409, "invalid_state")
    assert code(act(client, "chief", asked, "start")) == (409, "invalid_state")
    assert code(act(client, "chief", asked, "resolve", {"resolution": "x"}))[0] == 409
    act(client, "water", case, "start")
    assert code(act(client, "water", case, "start"))[0] == 409
    act(client, "water", case, "resolve", {"resolution": "first"})
    assert code(act(client, "water", case, "resolve", {"resolution": "second"}))[0] == 409
    assert view(client, "water", case).json()["resolution"] == "first"


@pytest.mark.parametrize(
    "action, body",
    [
        ("resolve", {}),
        ("resolve", {"resolution": "   "}),
        ("resolve", {"resolution": "x" * 4001}),
        ("approve", {"answer": ""}),
        ("rating", {"rating": 0}),
        ("rating", {"rating": 6}),
        ("rating", {"rating": "5"}),
        ("rating", {"rating": 5, "comment": "c" * 1001}),
    ],
)
def test_bad_bodies(client: TestClient, action: str, body: dict[str, Any]) -> None:
    assert code(act(client, "chief", new_case(client), action, body)) == (422, "validation_failed")


def test_each_reporter_rates_once_after_resolution(client: TestClient) -> None:
    case = new_case(client)
    rating = {"rating": 4, "comment": "Quick"}
    assert code(act(client, "asha", case, "rating", rating)) == (409, "invalid_state")
    act(client, "water", case, "resolve", {"resolution": "Fixed"})
    assert view(client, "asha", case).json()["my_rating"] is None
    saved = act(client, "asha", case, "rating", rating)
    assert saved.status_code == 201 and saved.json()["rating"] == 4
    assert code(act(client, "asha", case, "rating", {"rating": 1})) == (409, "invalid_state")
    assert view(client, "asha", case).json()["my_rating"]["comment"] == "Quick"
    # Only a reporter rates, whatever the role.
    assert code(act(client, "water", case, "rating", rating)) == (403, "forbidden")
    staff = view(client, "water", case)
    assert staff.json()["events"][-1]["action"] == "rated" and "Quick" not in staff.text


def test_a_staff_reporter_is_offered_the_rating(client: TestClient) -> None:
    case = str(submit(client, "water").json()["id"])
    act(client, "water", case, "resolve", {"resolution": "Fixed"})
    assert view(client, "water", case).json()["allowed_actions"] == [
        "precedent",
        "rating",
        "dispute",
    ]
    act(client, "water", case, "rating", {"rating": 5})
    assert view(client, "water", case).json()["allowed_actions"] == ["precedent", "dispute"]


@pytest.mark.anyio
async def test_two_officers_at_once_the_first_wins(client: TestClient) -> None:
    case = uuid.UUID(new_case(client))
    engine = create_async_engine(URL)
    actions = ActOnCase(SqlCaseStore(engine), Clock())
    officer = User(uid="o", role=Role.DEPT_OFFICER, department="Water")
    results = await asyncio.gather(
        *(actions.transition(officer, case, lifecycle.RESOLVE, f"note {n}") for n in range(6)),
        return_exceptions=True,
    )
    await engine.dispose()
    assert sum(isinstance(r, InvalidState) for r in results) == 5
    assert sum(not isinstance(r, BaseException) for r in results) == 1
    assert len(view(client, "water", str(case)).json()["events"]) == 2
