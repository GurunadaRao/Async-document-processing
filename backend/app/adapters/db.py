from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.config import get_settings
from app.domain.errors import DatabaseUnavailable


@lru_cache
def engine() -> AsyncEngine:
    return create_async_engine(get_settings().vmax_database_url, pool_pre_ping=True)


async def ping(database: AsyncEngine) -> None:
    """Raise DatabaseUnavailable unless the database answers."""
    try:
        async with database.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (OSError, InterfaceError, OperationalError) as exc:
        raise DatabaseUnavailable from exc
