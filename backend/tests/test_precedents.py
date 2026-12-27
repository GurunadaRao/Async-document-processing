"""Precedent notes: who may write one, what is refused, when it is searched and when it goes."""

import asyncio
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from storage_fake import STORE
from test_actions import act, code, new_case, question
from test_cases import PEOPLE, URL, Clock, NameVerifier, auth, view
from test_ingestion import later, sql
from test_passages import QueryEmbedder

from app.adapters.precedent_repo import SqlPrecedentStore
from app.config import Settings
from app.domain.errors import ContactDetail, CopiedText, ProviderBusy
from app.domain.precedents import check_note
from app.main import create_app
from app.services.precedents import IndexPrecedent

pytest_plugins = ["test_cases"]
database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

NOTE = "A cracked joint was replaced after closing the nearest valve."
REPORT = "Water has been gushing from the pipe outside the blue house since Monday"


@pytest.mark.parametrize(
    "note, error",
    [
        ("Call the plumber on 98765 43210 next time.", ContactDetail),
        ("Write to someone@example.org about it next time.", ContactDetail),
        (f"Seen: gushing from the pipe outside the blue house. {NOTE}", CopiedText),
        ("WATER HAS BEEN GUSHING, FROM THE PIPE outside: joint replaced.", CopiedText),
    ],
)
def test_contacts_and_copied_words_are_refused(note: str, error: type[Exception]) -> None:
    with pytest.raises(error):
        check_note(note, [REPORT])


def test_a_note_in_the_officers_words_is_accepted() -> None:
    check_note(NOTE, [REPORT])
    # Seven words in a row is a shared phrase, not a copy.
    check_note("It was gushing from the pipe outside the school.", [REPORT])
    check_note("The pipe leak was fixed by replacing a joint.", ["pipe leak"])


def test_a_short_report_repeated_whole_is_copied() -> None:
    with pytest.raises(CopiedText):
        check_note("Fixed: no water since morning, valve was shut.", ["No water since morning"])


@pytest.fixture
def embedder() -> QueryEmbedder:
    return QueryEmbedder()


@pytest.fixture
def client(clock: Clock, embedder: QueryEmbedder) -> Iterator[TestClient]:
    PEOPLE["head"] = ("dept_head", "Water")
    sql("TRUNCATE documents CASCADE")
    settings = Settings(_env_file=None, vmax_database_url=URL, auth_rate_limit_per_minute=1000)
    app = create_app(
        settings, verifier=NameVerifier(), clock=clock, storage=STORE, embedder=embedder
    )
    with TestClient(app) as client:
        yield client


def resolved(client: TestClient, **changes: Any) -> str:
    case = new_case(client, **({"description": REPORT} | changes))
    act(client, "water", case, "resolve", {"resolution": "Fixed"})
    return case


def write(client: TestClient, who: str, case: str, note: str = NOTE, **body: Any) -> Any:
    return act(client, who, case, "precedent", {"note": note, "confirmed": True} | body)


def index(clock: Clock, embedder: QueryEmbedder) -> bool:
    async def step() -> bool:
        engine = create_async_engine(URL)
        try:
            return await IndexPrecedent(SqlPrecedentStore(engine), embedder, clock).run_once()
        finally:
            await engine.dispose()

    return asyncio.run(step())


def found(client: TestClient) -> list[tuple[str, str]]:
    case = new_case(client)
    items = client.get(f"/v1/cases/{case}/passages", headers=auth("water")).json()["items"]
    return [(p["kind"], p["text"]) for p in items]


@database
def test_only_a_confirmed_indexed_note_is_searched(
    client: TestClient, embedder: QueryEmbedder
) -> None:
    case = resolved(client)
    assert "precedent" in view(client, "water", case).json()["allowed_actions"]
    assert write(client, "water", case, confirmed=False).status_code == 422
    assert write(client, "water", case, note="too short").status_code == 422
    assert code(write(client, "water", case, note=REPORT)) == (422, "copied_text")

    done = write(client, "water", case)
    assert done.status_code == 201, done.text
    assert done.json()["precedent"] == {"note": NOTE, "status": "queued"}
    assert "precedent" not in done.json()["allowed_actions"]
    assert code(write(client, "head", case)) == (409, "invalid_state")
    assert found(client) == []  # not indexed yet

    soon = later()
    assert index(soon, embedder) is True and index(soon, embedder) is False
    assert found(client) == [("precedent", NOTE)]
    assert view(client, "water", case).json()["precedent"]["status"] == "ready"
    assert "precedent" not in view(client, "asha", case).json()


@database
def test_who_may_write_and_when(client: TestClient) -> None:
    open_case = new_case(client)
    assert code(write(client, "water", open_case)) == (409, "invalid_state")
    case = resolved(client)
    assert code(write(client, "junior", case)) == (403, "forbidden")
    assert code(write(client, "asha", case)) == (403, "forbidden")
    asked = question(client)
    act(client, "junior", asked, "approve", {"answer": "Yes."})
    assert code(write(client, "water", asked)) == (403, "forbidden")
    assert write(client, "junior", asked).status_code == 201


@database
def test_a_dispute_retires_the_note(client: TestClient, embedder: QueryEmbedder) -> None:
    case = resolved(client)
    write(client, "water", case)
    index(later(), embedder)
    act(client, "asha", case, "dispute", {"reason": "It leaks again"})
    assert found(client) == []
    assert view(client, "water", case).json()["precedent"] is None
    act(client, "water", case, "resolve", {"resolution": "Fixed properly"})
    assert write(client, "water", case).status_code == 201


@database
def test_an_admin_lists_and_retires(client: TestClient, embedder: QueryEmbedder) -> None:
    case = resolved(client)
    write(client, "water", case)
    index(later(), embedder)
    assert client.get("/v1/admin/precedents", headers=auth("water")).status_code == 403
    [item] = client.get("/v1/admin/precedents", headers=auth("admin")).json()["items"]
    assert (item["department"], item["note"], item["status"]) == ("Water", NOTE, "ready")

    url = f"/v1/admin/precedents/{item['id']}/retire"
    assert client.post(url, headers=auth("water")).status_code == 403
    assert client.post(url, headers=auth("admin")).json()["status"] == "retired"
    assert code(client.post(url, headers=auth("admin"))) == (409, "invalid_state")
    assert found(client) == []
    events = view(client, "water", case).json()["events"]
    assert events[-1]["action"] == "precedent_retired"


@database
def test_a_note_retired_while_waiting_is_never_indexed(
    client: TestClient, embedder: QueryEmbedder
) -> None:
    case = resolved(client)
    write(client, "water", case)
    soon = later()
    embedder.fail = ProviderBusy()
    assert index(soon, embedder) is True and index(soon, embedder) is False  # waits
    act(client, "asha", case, "dispute", {"reason": "It leaks again"})
    embedder.fail = None
    soon.now += timedelta(minutes=16)
    assert index(soon, embedder) is False
    assert found(client) == []
