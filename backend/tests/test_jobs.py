import asyncio

import pytest
from fastapi.testclient import TestClient

from app import jobs
from app.config import Settings
from app.main import create_app


@pytest.mark.anyio
async def test_a_failed_step_does_not_end_the_schedule() -> None:
    calls = 0
    done = asyncio.Event()

    async def step() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("database away")
        done.set()

    task = asyncio.create_task(jobs.every(0, step))
    await asyncio.wait_for(done.wait(), 5)
    task.cancel()
    assert calls >= 2


@pytest.mark.parametrize("on", [False, True])
def test_the_api_runs_the_jobs_only_when_told_to(on: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    async def fake() -> None:
        seen.append("started")
        try:
            await asyncio.Event().wait()
        finally:
            seen.append("stopped")

    monkeypatch.setattr(jobs, "run", fake)
    with TestClient(create_app(Settings(_env_file=None, run_jobs_in_api=on))) as client:
        assert client.get("/healthz").status_code == 200
    assert seen == (["started", "stopped"] if on else [])
