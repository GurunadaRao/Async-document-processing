"""Needs PostgreSQL. Set TEST_DATABASE_URL to an empty database that may be wiped."""

import os
import re
from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.domain.departments import DEPARTMENTS, UNASSIGNED
from app.domain.policy import Role
from app.services.roles import set_role

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


def migrate(direction: str, revision: str) -> None:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", URL)
    getattr(command, direction)(config, revision)


@pytest.fixture(scope="module", autouse=True)
def schema() -> None:
    migrate("upgrade", "head")
    migrate("downgrade", "base")
    migrate("upgrade", "head")


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE staff"))
    yield engine
    await engine.dispose()


class FakeIdentity:
    def __init__(self, uid: str = "u1", enrolled: bool = True) -> None:
        self.uid = uid
        self.enrolled = enrolled
        self.claims: dict[str, str] | None = None

    def uid_for(self, email: str) -> str:
        return self.uid

    def has_second_factor(self, uid: str) -> bool:
        return self.enrolled

    def set_claims(self, uid: str, claims: dict[str, str]) -> None:
        self.claims = claims


async def rows(engine: AsyncEngine, sql: str) -> list[tuple[object, ...]]:
    async with engine.connect() as conn:
        return [tuple(r) for r in await conn.execute(text(sql))]


@pytest.mark.anyio
async def test_departments_match_the_database(engine: AsyncEngine) -> None:
    definition = str(
        (await rows(engine, "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                            "WHERE conname = 'cases_department_check'"))[0][0]
    )  # fmt: skip
    assert set(re.findall(r"'(\w+)'", definition)) == {*DEPARTMENTS, UNASSIGNED}


@pytest.mark.anyio
async def test_set_role_records_event_and_staff(engine: AsyncEngine) -> None:
    identity = FakeIdentity()
    await set_role(engine, identity, actor="cli:t", email="a@b.c", role=Role.DEPT_HEAD,
                   department="Water")  # fmt: skip
    assert identity.claims == {"role": "dept_head", "department": "Water"}
    assert await rows(engine, "SELECT uid, role, department FROM staff") == [
        ("u1", "dept_head", "Water")
    ]
    await set_role(engine, identity, actor="cli:t", email="a@b.c", role=Role.CITIZEN)
    assert await rows(engine, "SELECT uid FROM staff") == []
    assert len(await rows(engine, "SELECT 1 FROM case_events WHERE actor_uid = 'cli:t'")) >= 2


@pytest.mark.anyio
async def test_no_claim_when_the_event_cannot_be_written(engine: AsyncEngine) -> None:
    identity = FakeIdentity()
    with pytest.raises(Exception, match="actor_uid"):
        await set_role(engine, identity, actor=None, email="a@b.c",  # type: ignore[arg-type]
                       role=Role.COMMISSIONER)  # fmt: skip
    assert identity.claims is None


@pytest.mark.anyio
async def test_department_role_needs_a_department(engine: AsyncEngine) -> None:
    with pytest.raises(ValueError, match="department"):
        await set_role(engine, FakeIdentity(), actor="cli:t", email="a@b.c",
                       role=Role.DEPT_OFFICER)  # fmt: skip


@pytest.mark.anyio
@pytest.mark.parametrize("role", [Role.ADMIN, Role.DEPT_HEAD, Role.COMMISSIONER])
async def test_privileged_role_needs_an_enrolled_authenticator(
    engine: AsyncEngine, role: Role
) -> None:
    identity = FakeIdentity(enrolled=False)
    with pytest.raises(ValueError, match="authenticator"):
        await set_role(engine, identity, actor="cli:t", email="a@b.c", role=role,
                       department="Water")  # fmt: skip
    assert identity.claims is None
    assert await rows(engine, "SELECT uid FROM staff") == []
