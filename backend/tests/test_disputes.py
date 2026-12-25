"""Change priority, reassign and dispute."""

import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from test_actions import act, code, new_case, question
from test_cases import URL, Clock, submit, view

from app.adapters.case_repo import SqlCaseStore
from app.domain.errors import InvalidState
from app.domain.policy import User
from app.services.act_on_case import ActOnCase

pytest_plugins = ["test_cases"]
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

REASON = {"reason": "Still leaking"}


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


def resolved(client: TestClient, **changes: Any) -> str:
    case = new_case(client, **changes)
    act(client, "water", case, "resolve", {"resolution": "Fixed"})
    return case


def test_priority_moves_the_deadline(client: TestClient, clock: Clock) -> None:
    case = new_case(client)
    start = clock.now
    clock.now += timedelta(hours=3)
    for priority, hours in [("critical", 4), ("high", 12), ("low", 72), ("medium", 48)]:
        body = act(client, "water", case, "priority", {"priority": priority}).json()
        assert at(body["deadline_at"]) == start + timedelta(hours=hours), priority
    assert body["events"][-1]["detail"] == {"from": "low", "to": "medium"}
    again = act(client, "water", case, "priority", {"priority": "medium"})
    assert again.status_code == 200 and len(again.json()["events"]) == 5


def test_priority_refusals(client: TestClient) -> None:
    high = {"priority": "high"}
    case = new_case(client)
    assert code(act(client, "junior", case, "priority", high))[0] == 403
    assert code(act(client, "asha", case, "priority", high))[0] == 403
    assert code(act(client, "roads", case, "priority", high))[0] == 404
    assert code(act(client, "water", case, "priority", {"priority": "urgent"}))[0] == 422
    assert code(act(client, "water", question(client), "priority", high))[0] == 409
    assert code(act(client, "water", resolved(client), "priority", high))[0] == 409


@pytest.mark.parametrize("kind", ["problem", "question"])
def test_reassign_keeps_status_and_deadline(client: TestClient, kind: str) -> None:
    case = new_case(client, type=kind, department="Unassigned")
    before = view(client, "chief", case).json()
    after = act(client, "chief", case, "reassign", {"department": "Roads"}).json()
    assert after["department"] == "Roads"
    assert (after["status"], after["deadline_at"]) == (before["status"], before["deadline_at"])
    assert after["events"][-1]["detail"] == {"from": "Unassigned", "to": "Roads"}
    assert view(client, "roads", case).status_code == 200


def test_reassign_refusals(client: TestClient) -> None:
    case = new_case(client)
    roads = {"department": "Roads"}
    for who in ("water", "head", "junior", "asha"):
        assert code(act(client, who, case, "reassign", roads))[0] == 403, who
    assert code(act(client, "roads", case, "reassign", roads))[0] == 404
    assert code(act(client, "chief", case, "reassign", {"department": "Unassigned"}))[0] == 422
    assert code(act(client, "chief", case, "reassign", {"department": "Water"}))[0] == 409
    assert code(act(client, "chief", resolved(client), "reassign", roads))[0] == 409


def test_dispute_reopens_the_case(client: TestClient, clock: Clock) -> None:
    case = resolved(client)
    act(client, "asha", case, "rating", {"rating": 1})
    clock.now += timedelta(days=2)
    assert view(client, "asha", case).json()["can_dispute"] is True
    response = act(client, "asha", case, "dispute", REASON)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "open" and body["resolution"] is None
    assert body["my_rating"] is None and body["can_dispute"] is False
    assert "priority" not in body and "Still leaking" not in response.text

    staff = view(client, "water", case).json()
    assert staff["escalation_level"] == 1
    assert at(staff["deadline_at"]) == clock.now + timedelta(hours=48)
    assert staff["dispute"]["reason"] == "Still leaking"
    assert staff["events"][-1] | {"created_at": ""} == {
        "action": "disputed", "actor": "reporter", "detail": {}, "created_at": ""
    }  # fmt: skip


def test_dispute_once_then_rate_the_final_fix(client: TestClient) -> None:
    case = resolved(client)
    act(client, "asha", case, "dispute", REASON)
    act(client, "water", case, "resolve", {"resolution": "Fixed properly"})
    body = view(client, "asha", case).json()
    assert body["resolution"] == "Fixed properly" and body["can_dispute"] is False
    assert code(act(client, "asha", case, "dispute", REASON)) == (409, "invalid_state")
    assert act(client, "asha", case, "rating", {"rating": 5}).status_code == 201


@pytest.mark.parametrize(
    "after, status", [(timedelta(days=7), 200), (timedelta(days=7, seconds=1), 409)]
)
def test_dispute_window(client: TestClient, clock: Clock, after: timedelta, status: int) -> None:
    case = resolved(client)
    clock.now += after
    assert view(client, "asha", case).json()["can_dispute"] is (status == 200)
    assert act(client, "asha", case, "dispute", REASON).status_code == status


def test_dispute_refusals(client: TestClient) -> None:
    case = resolved(client)
    assert code(act(client, "water", case, "dispute", REASON))[0] == 403  # not a reporter
    assert code(act(client, "ravi", case, "dispute", REASON))[0] == 404
    assert code(act(client, "asha", case, "dispute", {"reason": " no "}))[0] == 422
    assert code(act(client, "asha", new_case(client), "dispute", REASON))[0] == 409
    asked = question(client)
    act(client, "chief", asked, "approve", {"answer": "Mondays"})
    assert view(client, "asha", asked).json()["can_dispute"] is False
    assert code(act(client, "asha", asked, "dispute", REASON))[0] == 409


def test_a_staff_reporter_gets_the_citizen_view_back(client: TestClient) -> None:
    case = str(submit(client, "water").json()["id"])
    act(client, "water", case, "resolve", {"resolution": "Fixed"})
    body = act(client, "water", case, "dispute", REASON).json()
    assert "priority" not in body and body["my_reports"]


@pytest.mark.anyio
async def test_a_rating_sent_during_a_dispute_is_not_kept(client: TestClient) -> None:
    ids = [uuid.UUID(resolved(client)) for _ in range(4)]
    engine = create_async_engine(URL)
    actions = ActOnCase(SqlCaseStore(engine), Clock())
    asha = User(uid="asha")
    for case in ids:
        results = await asyncio.gather(
            actions.dispute(asha, case, "Still leaking"),
            actions.rate(asha, case, 5, None),
            return_exceptions=True,
        )
        assert not isinstance(results[0], BaseException), results[0]
        # Rated first and then cleared, or refused because the case had reopened.
        assert not isinstance(results[1], Exception) or isinstance(results[1], InvalidState)
        assert view(client, "asha", str(case)).json()["my_rating"] is None
    await engine.dispose()
