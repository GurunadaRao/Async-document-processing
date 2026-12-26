"""Duplicate merging and split: place and meaning boundaries, the one rise, races and who may."""

import asyncio
import uuid
from collections.abc import Iterator
from datetime import timedelta
from math import sqrt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from storage_fake import STORE
from test_actions import act, code
from test_cases import PEOPLE, URL, Clock, NameVerifier, auth, listed, submit, view
from test_ingestion import sql
from test_notifications import inbox

from app.adapters.case_repo import SqlCaseStore
from app.adapters.embedder import DIMENSIONS
from app.config import Settings
from app.domain import duplicates
from app.domain.cases import CaseType, NewReport, Priority
from app.domain.errors import ProviderBusy
from app.domain.policy import User
from app.main import create_app
from app.services.submit_case import SubmitCase

pytest_plugins = ["test_cases"]
database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

NEIGHBOURS = ["asha", "ravi", "n3", "n4", "n5", "n6"]


def vector(similar: float) -> list[float]:
    """A vector with this cosine similarity to vector(1.0)."""
    return [similar, sqrt(1 - similar * similar)] + [0.0] * (DIMENSIONS - 2)


class Meanings:
    """A description's meaning is its similarity to the usual leak: "leak 0.95" gives 0.95."""

    model = "fake"

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.fail: Exception | None = None
        self.delay = 0.0

    async def embed_reports(self, texts: list[str]) -> list[list[float]]:
        self.sent += texts
        await asyncio.sleep(self.delay)
        if self.fail:
            raise self.fail
        return [vector(float(t.split()[1])) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return vector(1.0)

    async def embed_passages(self, title: str, texts: list[str]) -> list[list[float]]:
        return [vector(1.0) for _ in texts]


LEAK = "leak 1.0"


def candidate(similar: float = 1.0, **place: Any) -> duplicates.Candidate:
    values = {"ward": "Ward 4", "latitude": None, "longitude": None} | place
    return duplicates.Candidate(uuid.uuid4(), vector=vector(similar), **values)


def new(**place: Any) -> NewReport:
    return NewReport(CaseType.PROBLEM, "Water", place.pop("ward", "Ward 4"), LEAK, **place)


def test_the_meaning_cut_off() -> None:
    assert duplicates.closest(new(), vector(1.0), [candidate(0.9101)]) is not None
    assert duplicates.closest(new(), vector(1.0), [candidate(0.9099)]) is None
    best, other = candidate(0.99), candidate(0.95)
    assert duplicates.closest(new(), vector(1.0), [other, best]) == best.case_id


def test_the_distance_and_ward_rules() -> None:
    here = new(latitude=12.9716, longitude=77.5946)
    # 0.001 degrees of latitude is about 111 m.
    assert duplicates.is_near(here, candidate(latitude=12.9738, longitude=77.5946, ward="x"))
    assert not duplicates.is_near(here, candidate(latitude=12.9740, longitude=77.5946))
    assert duplicates.is_near(here, candidate(ward="ward 4"))  # one side has no coordinates
    assert not duplicates.is_near(new(ward="Ward 5"), candidate(latitude=1.0, longitude=1.0))


def test_one_level_up_and_never_past_critical() -> None:
    assert duplicates.boosted(Priority.MEDIUM) is Priority.HIGH
    assert duplicates.boosted(Priority.CRITICAL) is None


@pytest.fixture
def meanings() -> Meanings:
    return Meanings()


@pytest.fixture
def client(clock: Clock, meanings: Meanings) -> Iterator[TestClient]:
    PEOPLE.update({name: (None, None) for name in NEIGHBOURS} | {"head": ("dept_head", "Water")})
    sql("TRUNCATE staff")
    sql(
        "INSERT INTO staff (uid, role, department) VALUES "
        "('head', 'dept_head', 'Water'), ('chief', 'commissioner', NULL)"
    )
    settings = Settings(_env_file=None, vmax_database_url=URL, auth_rate_limit_per_minute=1000)
    app = create_app(
        settings, verifier=NameVerifier(), clock=clock, storage=STORE, embedder=meanings
    )
    with TestClient(app) as client:
        yield client
    sql("TRUNCATE staff")


def send(client: TestClient, who: str, **changes: Any) -> Any:
    response = submit(client, who, **({"description": LEAK} | changes))
    assert response.status_code == 201, response.text
    return response.json()


def staff(client: TestClient, case: str) -> Any:
    return view(client, "chief", case).json()


@database
def test_a_duplicate_joins_the_open_case(client: TestClient, meanings: Meanings) -> None:
    first = send(client, "asha")
    second = send(client, "ravi", description="leak 0.95 call 98765 43210")
    assert first["merged"] is False and second["merged"] is True
    assert second["tracking_id"] == first["tracking_id"]
    assert [r["description"] for r in second["my_reports"]] == ["leak 0.95 call 98765 43210"]
    assert "[phone]" in meanings.sent[-1]
    case = staff(client, first["id"])
    assert case["report_count"] == 2 and case["priority"] == "medium"
    assert [(e["action"], e["actor"]) for e in case["events"]][-1] == ("merged", "reporter")
    assert inbox(client, "asha") == ["submitted"]  # not told again
    assert inbox(client, "ravi") == ["submitted"]
    assert inbox(client, "head") == ["assigned"]
    act(client, "water", first["id"], "resolve", {"resolution": "Fixed"})
    assert view(client, "ravi", first["id"]).json()["resolution"] == "Fixed"


@database
@pytest.mark.parametrize(
    "changes",
    [
        {"description": "leak 0.90"},
        {"department": "Roads"},
        {"type": "question"},
        {"ward": "Ward 5"},
    ],
)
def test_what_does_not_merge(client: TestClient, changes: dict[str, str]) -> None:
    send(client, "asha")
    assert send(client, "ravi", **changes)["merged"] is False


@database
def test_a_resolved_case_is_not_joined(client: TestClient) -> None:
    first = send(client, "asha")
    act(client, "water", first["id"], "resolve", {"resolution": "Fixed"})
    assert send(client, "ravi")["merged"] is False


@database
@pytest.mark.parametrize("fault", ["busy", "slow", "bug"])
def test_without_the_provider_a_report_gets_its_own_case(
    client: TestClient, meanings: Meanings, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    send(client, "asha")
    if fault != "slow":
        meanings.fail = ProviderBusy() if fault == "busy" else KeyError("embeddings")
    else:
        monkeypatch.setattr("app.services.submit_case.MATCH_TIMEOUT", 0.01)
        meanings.delay = 1.0
    assert send(client, "ravi")["merged"] is False


@database
def test_a_repeated_key_asks_the_provider_nothing(client: TestClient, meanings: Meanings) -> None:
    send(client, "asha")
    key = str(uuid.uuid4())
    first = submit(client, "ravi", key, description=LEAK)
    asked = len(meanings.sent)
    again = submit(client, "ravi", key, description=LEAK)
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert len(meanings.sent) == asked


@database
def test_five_reporters_raise_the_priority_once(client: TestClient, clock: Clock) -> None:
    case = send(client, "asha")["id"]
    send(client, "asha")  # the same person again is not another reporter
    for who in NEIGHBOURS[1:4]:
        send(client, who)
    before = staff(client, case)
    assert (before["report_count"], before["priority"]) == (5, "medium")

    clock.now += timedelta(minutes=5)
    send(client, "n5")
    after = staff(client, case)
    assert after["priority"] == "high" and after["deadline_at"] < before["deadline_at"]
    send(client, "n6")
    final = staff(client, case)
    assert final["priority"] == "high"
    changes = [e for e in final["events"] if e["action"] == "priority_changed"]
    assert [(e["actor"], e["detail"]) for e in changes] == [
        ("system", {"from": "medium", "to": "high"})
    ]


@database
def test_a_priority_a_person_set_is_left(client: TestClient) -> None:
    case = send(client, "asha")["id"]
    act(client, "water", case, "priority", {"priority": "low"})
    for who in NEIGHBOURS[1:]:
        send(client, who)
    assert staff(client, case)["priority"] == "low"


@database
def test_reports_sent_together_make_one_case(client: TestClient, clock: Clock) -> None:
    async def both() -> set[uuid.UUID]:
        engine = create_async_engine(URL)
        slow = Meanings()
        slow.delay = 0.05
        submit_case = SubmitCase(SqlCaseStore(engine), clock, slow)
        try:
            done = await asyncio.gather(
                *(submit_case(User(uid=who), uuid.uuid4(), new()) for who in NEIGHBOURS)
            )
        finally:
            await engine.dispose()
        return {d.case.id for d in done}

    assert len(asyncio.run(both())) == 1


def split(client: TestClient, who: str, case: str, report: str) -> Any:
    return client.post(f"/v1/cases/{case}/reports/{report}/split", headers=auth(who))


@database
def test_the_commissioner_splits_a_wrong_merge(client: TestClient, clock: Clock) -> None:
    case = send(client, "asha")["id"]
    assert "split" not in staff(client, case)["allowed_actions"]
    only = staff(client, case)["reports"][0]["id"]
    assert code(split(client, "chief", case, only)) == (409, "invalid_state")

    send(client, "ravi", ward="ward 4")
    reported = clock.now
    clock.now += timedelta(hours=3)
    before = staff(client, case)
    assert "split" in before["allowed_actions"]
    second = before["reports"][1]["id"]
    assert code(split(client, "head", case, second)) == (403, "forbidden")
    assert code(split(client, "chief", case, str(uuid.uuid4()))) == (404, "not_found")

    done = split(client, "chief", case, second)
    assert done.status_code == 200, done.text
    assert done.json()["report_count"] == 1
    assert [e["action"] for e in done.json()["events"]][-1] == "split"
    [moved] = listed(client, "ravi")
    assert moved["id"] != case and moved["ward"] == "ward 4"
    assert view(client, "ravi", case).status_code == 404
    new_case = staff(client, moved["id"])
    assert new_case["created_at"].startswith(reported.strftime("%Y-%m-%dT%H:%M"))
    assert new_case["priority"] == "medium" and new_case["reports"][0]["id"] == second
    assert inbox(client, "ravi") == ["submitted", "submitted"]
    assert inbox(client, "head") == ["assigned", "assigned"]


@database
def test_splitting_the_first_question_redrafts_both(client: TestClient) -> None:
    case = send(client, "asha", type="question")["id"]
    send(client, "ravi", type="question")
    sql("UPDATE cases SET draft_answer = 'old', draft_citations = '[]'")
    sql("UPDATE triage_runs SET status = 'done'")
    first = staff(client, case)["reports"][0]["id"]
    done = split(client, "chief", case, first).json()
    assert (done["draft_answer"], done["draft_state"]) == (None, "waiting")
    [moved] = listed(client, "asha")
    assert staff(client, moved["id"])["draft_state"] == "waiting"
