import asyncio
from collections.abc import AsyncIterator, Callable
from secrets import randbits

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine

from commute.config import Settings
from commute.database import Commuter, database


def pytest_asyncio_loop_factories() -> dict[str, Callable[[], asyncio.AbstractEventLoop]]:
    return {"selector": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    settings = Settings(db_name="commute_test", offline=True)
    if not settings.db_password.get_secret_value():
        pytest.skip("Local PostgreSQL required")
    db = database(settings)
    try:
        yield db
    finally:
        await db.dispose()


@pytest.fixture
async def uid(engine: AsyncEngine) -> AsyncIterator[int]:
    identity = randbits(50) + 1
    try:
        yield identity
    finally:
        async with engine.begin() as conn:
            await conn.execute(
                delete(Commuter).where(Commuter.telegram_id.in_([identity, identity + 1]))
            )
