"""Browser push: whose devices, what is sent, and when it is given up."""

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from test_cases import URL, Clock, auth, submit
from test_ingestion import later, sql

from app.adapters.push_repo import SqlPushStore
from app.domain.push import MAX_DEVICES, PushResult
from app.services.push import SendPushes

pytest_plugins = ["test_cases"]
database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


class FakePusher:
    def __init__(self, dead: tuple[str, ...] = (), broken: bool = False) -> None:
        self.dead, self.broken = dead, broken
        self.sent: list[tuple[list[str], dict[str, str]]] = []

    async def send(self, tokens: list[str], data: dict[str, str]) -> PushResult:
        self.sent.append((sorted(tokens), data))
        dead = [t for t in tokens if t in self.dead]
        delivered = 0 if self.broken else len(tokens) - len(dead)
        return PushResult(delivered, dead)


def run(clock: Clock, pusher: FakePusher) -> bool:
    async def step() -> bool:
        engine = create_async_engine(URL)
        try:
            return await SendPushes(SqlPushStore(engine), pusher, clock).run_once()
        finally:
            await engine.dispose()

    return asyncio.run(step())


def device(client: TestClient, who: str, token: str, method: str = "POST") -> Any:
    return client.request(method, "/v1/devices", json={"token": token}, headers=auth(who))


def stored() -> list[tuple[str, str]]:
    async def read() -> list[tuple[str, str]]:
        engine = create_async_engine(URL)
        try:
            async with engine.connect() as conn:
                found = await conn.execute(
                    text("SELECT uid, token FROM device_tokens ORDER BY token")
                )
                return [(row[0], row[1]) for row in found]
        finally:
            await engine.dispose()

    return asyncio.run(read())


@pytest.fixture
def empty() -> None:
    sql("TRUNCATE device_tokens, notifications")


@database
@pytest.mark.usefixtures("empty")
def test_a_user_registers_and_removes_only_their_own(client: TestClient) -> None:
    assert device(client, "asha", "one").status_code == 204
    assert device(client, "ravi", "one", "DELETE").status_code == 204
    assert stored() == [("asha", "one")]
    device(client, "ravi", "one")  # the same browser, now someone else's
    assert stored() == [("ravi", "one")]
    device(client, "ravi", "one", "DELETE")
    assert stored() == []
    assert device(client, "asha", "has space").status_code == 422
    assert client.post("/v1/devices", json={"token": "x"}).status_code == 401
    for number in range(MAX_DEVICES + 2):
        device(client, "asha", f"t{number:02}")
    assert len(stored()) == MAX_DEVICES


@database
@pytest.mark.usefixtures("empty")
def test_a_push_names_the_case_and_carries_no_text(client: TestClient) -> None:
    device(client, "asha", "live")
    device(client, "asha", "gone")
    case = submit(client, "asha").json()
    pusher = FakePusher(dead=("gone",))
    soon = later()
    assert run(soon, pusher) is True and run(soon, pusher) is False
    [(tokens, data)] = pusher.sent  # the department's head has no device
    assert tokens == ["gone", "live"]
    assert data == {"case_id": case["id"], "tracking_id": case["tracking_id"], "kind": "submitted"}
    assert stored() == [("asha", "live")]


@database
@pytest.mark.usefixtures("empty")
def test_a_failed_push_is_retried_and_then_given_up(client: TestClient) -> None:
    device(client, "asha", "live")
    submit(client, "asha")
    pusher = FakePusher(broken=True)
    soon = later()
    for _ in range(4):
        run(soon, pusher)
        soon.now += timedelta(minutes=6)
    assert len(pusher.sent) == 3
