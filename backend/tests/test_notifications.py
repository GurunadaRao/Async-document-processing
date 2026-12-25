"""Each event reaches the right users once; users reach only their own."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_actions import act, new_case, question
from test_cases import PEOPLE, URL, auth, submit
from test_ingestion import sql

pytest_plugins = ["test_cases"]
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture(autouse=True)
def staff() -> Iterator[None]:
    """What `set_role` mirrors: the Water department has a head, the others do not."""
    sql("TRUNCATE staff")
    sql(
        "INSERT INTO staff (uid, role, department) VALUES "
        "('head', 'dept_head', 'Water'), ('chief', 'commissioner', NULL), "
        "('water', 'dept_officer', 'Water')"
    )
    PEOPLE["head"] = ("dept_head", "Water")
    yield
    sql("TRUNCATE staff")


def inbox(client: TestClient, who: str) -> list[str]:
    """Kinds, oldest first."""
    body = client.get("/v1/notifications?limit=100", headers=auth(who)).json()
    return [item["kind"] for item in reversed(body["items"])]


def everyone(client: TestClient) -> dict[str, list[str]]:
    people = ("asha", "head", "chief", "water")
    return {who: found for who in people if (found := inbox(client, who))}


def test_each_event_reaches_the_right_users(client: TestClient) -> None:
    case = new_case(client)
    assert everyone(client) == {"asha": ["submitted"], "head": ["assigned"]}
    act(client, "water", case, "start")
    act(client, "water", case, "resolve", {"resolution": "Fixed"})
    act(client, "asha", case, "rating", {"rating": 1})  # tells nobody
    act(client, "asha", case, "dispute", {"reason": "Still leaking"})
    assert everyone(client) == {
        "asha": ["submitted", "started", "resolved", "disputed"],
        "head": ["assigned", "disputed"],
    }


def test_the_commissioner_stands_in_where_there_is_no_head(client: TestClient) -> None:
    new_case(client, department="Roads")
    case = new_case(client, department="Unassigned")
    assert inbox(client, "chief") == ["assigned", "assigned"]
    assert inbox(client, "head") == []
    act(client, "chief", case, "reassign", {"department": "Water"})
    assert inbox(client, "head") == ["assigned"]
    act(client, "chief", case, "reassign", {"department": "Sanitation"})
    assert inbox(client, "chief") == ["assigned", "assigned", "assigned"]


def test_an_approved_answer_is_resolved_and_a_priority_change_is_silent(
    client: TestClient,
) -> None:
    asked = question(client)
    act(client, "chief", asked, "approve", {"answer": "Mondays"})
    assert inbox(client, "asha") == ["submitted", "resolved"]
    problem = new_case(client)
    before = everyone(client)
    act(client, "water", problem, "priority", {"priority": "high"})
    assert everyone(client) == before


def test_a_repeated_or_refused_change_tells_nobody_again(client: TestClient) -> None:
    first = submit(client, "asha", key="3f2f8b0e-6d0a-4d3c-9a0f-6a2b6c1a1111")
    submit(client, "asha", key="3f2f8b0e-6d0a-4d3c-9a0f-6a2b6c1a1111")
    case = str(first.json()["id"])
    act(client, "water", case, "start")
    assert act(client, "water", case, "start").status_code == 409
    assert inbox(client, "asha") == ["submitted", "started"]


def test_one_notification_for_a_reporter_who_is_also_the_head(client: TestClient) -> None:
    case = str(submit(client, "head").json()["id"])
    act(client, "water", case, "resolve", {"resolution": "Fixed"})
    act(client, "head", case, "dispute", {"reason": "Still leaking"})
    assert inbox(client, "head").count("disputed") == 1


def test_reading(client: TestClient) -> None:
    for _ in range(3):
        new_case(client)

    def page(query: str = "", who: str = "asha") -> Any:
        return client.get(f"/v1/notifications{query}", headers=auth(who)).json()

    first = page("?limit=2")
    assert first["unread"] == 3 and len(first["items"]) == 2
    assert set(first["items"][0]) == {"id", "kind", "case_id", "tracking_id", "created_at",
                                      "read_at"}  # fmt: skip
    rest = page(f"?limit=2&cursor={first['next_cursor']}")
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None

    one = first["items"][0]["id"]
    path = f"/v1/notifications/{one}/read"
    assert client.post(path, headers=auth("ravi")).status_code == 404  # someone else's
    assert client.post(path, headers=auth("asha")).status_code == 204
    read_at = page()["items"][0]["read_at"]
    assert client.post(path, headers=auth("asha")).status_code == 204
    assert page()["items"][0]["read_at"] == read_at and page()["unread"] == 2
    assert page("", "ravi") == {"items": [], "next_cursor": None, "unread": 0}
    assert client.get("/v1/notifications?cursor=x", headers=auth("asha")).status_code == 400
    assert client.get("/v1/notifications").status_code == 401
