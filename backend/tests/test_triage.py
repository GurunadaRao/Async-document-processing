"""Triage: the score boundaries, what is refused, what a person decided, routing and who sees."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from storage_fake import STORE
from test_actions import act, new_case, question
from test_cases import PEOPLE, URL, Clock, NameVerifier, view
from test_drafts import FakeDrafter, reply, seen, work
from test_ingestion import later, sql
from test_notifications import inbox
from test_passages import QueryEmbedder, live

from app.config import Settings
from app.domain import triage
from app.domain.cases import Priority
from app.domain.errors import ProviderBusy
from app.main import create_app

pytest_plugins = ["test_cases"]
database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.mark.parametrize(
    "score, expected",
    [
        (24, Priority.LOW),
        (25, Priority.MEDIUM),
        (49, Priority.MEDIUM),
        (50, Priority.HIGH),
        (74, Priority.HIGH),
        (75, Priority.CRITICAL),
    ],
)
def test_the_priority_bands(score: int, expected: Priority) -> None:
    assert triage.priority_for(score) is expected


def test_five_reporters_add_to_the_score() -> None:
    assert triage.severity(Priority.MEDIUM, 4) == 35
    assert triage.severity(Priority.MEDIUM, 5) == 60
    assert triage.severity(None, 1) == 35  # unknown counts as medium
    assert triage.severity(Priority.CRITICAL, 5) == 110


def verdict(**changes: Any) -> dict[str, Any]:
    base = {"department": "Water", "routine": False, "urgency": "high", "reason": " No water. "}
    return base | changes


def test_an_allowed_classification() -> None:
    found = triage.accept(verdict())
    assert found == triage.Classification("Water", False, Priority.HIGH, "No water.")


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "Water",
        verdict(department="Unassigned"),
        verdict(department="Parks"),
        verdict(routine="no"),
        verdict(urgency="urgent"),
        verdict(reason=""),
        verdict(reason="x" * 501),
        verdict(reason=None),
    ],
)
def test_a_reply_outside_the_allowed_values_is_refused(bad: object) -> None:
    assert triage.accept(bad) is None


@pytest.fixture
def embedder() -> QueryEmbedder:
    return QueryEmbedder()


@pytest.fixture
def client(clock: Clock, embedder: QueryEmbedder) -> Iterator[TestClient]:
    PEOPLE["head"] = ("dept_head", "Water")
    sql("TRUNCATE documents CASCADE")
    sql("TRUNCATE staff")
    sql("INSERT INTO staff (uid, role, department) VALUES ('head', 'dept_head', 'Water')")
    settings = Settings(_env_file=None, vmax_database_url=URL, auth_rate_limit_per_minute=1000)
    app = create_app(
        settings, verifier=NameVerifier(), clock=clock, storage=STORE
    )  # submitting uses no AI
    with TestClient(app) as client:
        yield client
    sql("TRUNCATE staff")


def model(**changes: Any) -> FakeDrafter:
    fake = FakeDrafter()
    fake.verdict = verdict(**changes)
    return fake


def run(embedder: QueryEmbedder, fake: FakeDrafter) -> None:
    work(later(), embedder, fake)


def hours_left(body: Any) -> float:
    start, end = (datetime.fromisoformat(body[k]) for k in ("created_at", "deadline_at"))
    return (end - start) / timedelta(hours=1)


def system_changes(body: Any) -> list[tuple[str, Any]]:
    return [(e["action"], e["detail"]) for e in body["events"] if e["actor"] == "system"]


@database
def test_urgency_sets_priority_and_deadline(client: TestClient, embedder: QueryEmbedder) -> None:
    case = new_case(client)
    assert seen(client, "water", case)["triage"]["state"] == "waiting"
    run(embedder, model())
    body = seen(client, "water", case)
    assert body["priority"] == "high" and hours_left(body) == 12
    assert body["triage"] == {
        "state": "done",
        "suggested_department": "Water",
        "route": "site_visit",
        "urgency": "high",
        "reason": "No water.",
        "severity": 60,
    }
    assert system_changes(body) == [("priority_changed", {"from": "medium", "to": "high"})]
    citizen = view(client, "asha", case).json()
    assert "triage" not in citizen and "priority" not in citizen


@database
def test_a_lower_urgency_never_moves_the_deadline_later(
    client: TestClient, embedder: QueryEmbedder
) -> None:
    case = new_case(client)
    run(embedder, model(urgency="low"))
    body = seen(client, "water", case)
    assert body["priority"] == "low" and hours_left(body) == 48


@database
def test_an_unassigned_case_is_routed(client: TestClient, embedder: QueryEmbedder) -> None:
    case = new_case(client, department="Unassigned")
    run(embedder, model(urgency="medium"))
    body = seen(client, "water", case)
    assert body["department"] == "Water"
    assert system_changes(body) == [("reassigned", {"from": "Unassigned", "to": "Water"})]
    assert inbox(client, "head") == ["assigned"]


@database
def test_the_citizens_department_is_kept(client: TestClient, embedder: QueryEmbedder) -> None:
    case = new_case(client)
    run(embedder, model(department="Roads"))
    body = seen(client, "water", case)
    assert body["department"] == "Water"
    assert body["triage"]["suggested_department"] == "Roads"


@database
def test_what_a_person_set_is_left(client: TestClient, embedder: QueryEmbedder) -> None:
    case = new_case(client, department="Unassigned")
    act(client, "chief", case, "reassign", {"department": "Roads"})
    act(client, "chief", case, "priority", {"priority": "low"})
    run(embedder, model(urgency="critical"))
    body = seen(client, "chief", case)
    assert (body["department"], body["priority"]) == ("Roads", "low")
    assert system_changes(body) == []


@database
def test_a_resolved_case_is_left(client: TestClient, embedder: QueryEmbedder) -> None:
    case = new_case(client)
    act(client, "water", case, "resolve", {"resolution": "Fixed"})
    fake = model()
    run(embedder, fake)
    assert fake.classified == [] and seen(client, "water", case)["priority"] == "medium"
    assert seen(client, "water", case)["triage"]["state"] == "skipped"


@database
def test_a_bad_reply_or_no_ai_leaves_the_case_as_submitted(
    client: TestClient, embedder: QueryEmbedder
) -> None:
    case = new_case(client, department="Unassigned")
    untouched = seen(client, "chief", case)  # AI off: nothing has run
    assert (untouched["priority"], untouched["department"]) == ("medium", "Unassigned")
    run(embedder, model(urgency="urgent"))
    body = seen(client, "chief", case)
    assert (body["priority"], body["department"]) == ("medium", "Unassigned")
    assert body["triage"]["state"] == "done" and body["triage"]["urgency"] is None


@database
def test_a_routine_problem_gets_a_draft_for_those_who_resolve(
    client: TestClient, embedder: QueryEmbedder
) -> None:
    live(client, "rules.pdf", "Bins are collected on Mondays.")
    case = new_case(client)
    fake = model(routine=True, urgency="medium")
    run(embedder, fake)
    officer = seen(client, "water", case)
    assert (officer["draft_state"], officer["draft_answer"]) == ("ready", "15 days.")
    assert officer["status"] == "open" and officer["triage"]["route"] == "routine"
    junior = seen(client, "junior", case)  # may not resolve a problem
    assert junior["draft_answer"] is None and junior["triage"]["route"] == "routine"


@database
def test_a_site_visit_gets_no_draft(client: TestClient, embedder: QueryEmbedder) -> None:
    live(client, "rules.pdf", "text")
    case = new_case(client)
    fake = model()
    run(embedder, fake)
    assert fake.sent == [] and seen(client, "water", case)["draft_state"] is None


@database
def test_a_busy_draft_does_not_classify_again(client: TestClient, embedder: QueryEmbedder) -> None:
    live(client, "rules.pdf", "text")
    case = question(client)
    fake = model()
    fake.answer = reply()
    soon = later()

    async def busy(instructions: str, content: str, schema: dict[str, Any]) -> object:
        if schema is triage.SCHEMA:
            return await FakeDrafter.generate(fake, instructions, content, schema)
        raise ProviderBusy

    fake.generate = busy  # type: ignore[method-assign]
    work(soon, embedder, fake)
    body = seen(client, "chief", case)
    assert body["triage"]["urgency"] == "high" and body["draft_state"] == "waiting"

    del fake.generate  # type: ignore[method-assign]
    soon.now += timedelta(minutes=2)
    work(soon, embedder, fake)
    assert len(fake.classified) == 1
    assert seen(client, "chief", case)["draft_state"] == "ready"
