"""The at-risk rule, both escalation levels, who is told, and that a second run does nothing."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from test_actions import act, new_case, question
from test_cases import PEOPLE, URL, Clock, listed, view
from test_ingestion import sql
from test_notifications import inbox

from app.adapters.case_repo import SqlCaseStore
from app.domain.cases import CaseType, Status, is_at_risk, next_escalation
from app.services.escalate_cases import EscalateCases

pytest_plugins = ["test_cases"]
database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

START = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
DEADLINE = START + timedelta(hours=48)


@pytest.mark.parametrize(
    "hours, status, busy, expected",
    [
        (23.9, Status.OPEN, 0, False),  # over half left
        (24, Status.OPEN, 0, True),  # half left and not started
        (24, Status.IN_PROGRESS, 9, False),
        (24, Status.IN_PROGRESS, 10, True),  # half left in a busy department
        (35.9, Status.IN_PROGRESS, 0, False),
        (36, Status.IN_PROGRESS, 0, True),  # a quarter left
        (48, Status.OPEN, 99, False),  # overdue, no longer a prediction
        (40, Status.RESOLVED, 99, False),
    ],
)
def test_the_at_risk_rule(hours: float, status: Status, busy: int, expected: bool) -> None:
    now = START + timedelta(hours=hours)
    assert is_at_risk(CaseType.PROBLEM, status, START, DEADLINE, busy, now) is expected


def test_questions_are_never_at_risk() -> None:
    late = DEADLINE - timedelta(hours=1)
    status = Status.PENDING_APPROVAL
    assert not is_at_risk(CaseType.QUESTION, status, START, DEADLINE, 99, late)


@pytest.mark.parametrize(
    "level, risk, minutes, expected",
    [
        (0, False, -61, None),
        (0, False, -60, 1),
        (0, True, -600, 1),
        (0, False, 90, 1),
        (1, True, 59, None),
        (1, False, 60, 2),
        (2, True, 999, None),
    ],
)
def test_the_levels(level: int, risk: bool, minutes: int, expected: int | None) -> None:
    now = DEADLINE + timedelta(minutes=minutes)
    assert next_escalation(level, at_risk=risk, deadline_at=DEADLINE, now=now) == expected


@pytest.fixture
def staff() -> Iterator[None]:
    sql("TRUNCATE staff")
    sql(
        "INSERT INTO staff (uid, role, department) VALUES "
        "('head', 'dept_head', 'Water'), ('chief', 'commissioner', NULL)"
    )
    PEOPLE["head"] = ("dept_head", "Water")
    yield
    sql("TRUNCATE staff")


async def _escalate(clock: Clock) -> dict[int, int]:
    engine = create_async_engine(URL)
    try:
        return await EscalateCases(SqlCaseStore(engine), clock)()
    finally:
        await engine.dispose()


def escalate(clock: Clock) -> dict[int, int]:
    return asyncio.run(_escalate(clock))


def state(client: TestClient, case: str) -> Any:
    return view(client, "chief", case).json()


@database
@pytest.mark.usefixtures("staff")
def test_both_levels_against_a_fixed_clock(client: TestClient, clock: Clock) -> None:
    start = clock.now
    case = new_case(client)  # medium: 48 hours
    act(client, "water", case, "start")
    clock.now = start + timedelta(hours=35)
    assert escalate(clock) == {1: 0, 2: 0} and state(client, case)["at_risk"] is False

    clock.now = start + timedelta(hours=36)
    assert state(client, case)["at_risk"] is True
    assert escalate(clock) == {1: 1, 2: 0}
    assert escalate(clock) == {1: 0, 2: 0}  # a second run changes nothing
    assert inbox(client, "head").count("escalated") == 1
    assert inbox(client, "chief") == []

    clock.now = start + timedelta(hours=49)
    assert escalate(clock) == {1: 0, 2: 1}
    assert escalate(clock) == {1: 0, 2: 0}
    assert inbox(client, "chief") == ["escalated"]
    body = state(client, case)
    assert body["escalation_level"] == 2 and body["overdue"] is True
    events = [e for e in body["events"] if e["action"] == "escalated"]
    assert [(e["actor"], e["detail"]) for e in events] == [
        ("system", {"level": 1}),
        ("system", {"level": 2}),
    ]


@database
@pytest.mark.usefixtures("staff")
def test_a_very_late_case_passes_both_levels_and_others_are_left(
    client: TestClient, clock: Clock
) -> None:
    late = new_case(client, department="Roads")  # no head: the commissioner stands in
    asked = question(client)
    done = new_case(client)
    act(client, "water", done, "resolve", {"resolution": "Fixed"})
    before = len(inbox(client, "chief"))
    clock.now += timedelta(days=5)
    assert escalate(clock) == {1: 1, 2: 1}
    assert state(client, late)["escalation_level"] == 2
    assert state(client, asked)["escalation_level"] == 0
    assert state(client, done)["escalation_level"] == 0
    assert inbox(client, "chief")[before:] == ["escalated", "escalated"]


@database
def test_lists_mark_cases_for_staff_only(client: TestClient, clock: Clock) -> None:
    new_case(client)
    clock.now += timedelta(hours=40)
    assert listed(client, "water")[0]["at_risk"] is True
    assert "at_risk" not in listed(client, "asha")[0]
