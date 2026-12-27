from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.config import get_settings


@lru_cache
def engine() -> AsyncEngine:
    return create_async_engine(get_settings().vmax_database_url, pool_pre_ping=True)
