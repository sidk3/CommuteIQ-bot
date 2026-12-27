import asyncio
from pathlib import Path
from secrets import token_hex
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from pydantic import SecretStr
from sqlalchemy import delete, insert
from sqlalchemy.ext.asyncio import AsyncEngine

from commute.access import Access
from commute.config import ROUTES, Limits, Settings
from commute.database import Attempt, Commuter
from commute.onboarding import Onboarding
from commute.places import LocalGeocoder
from commute.telegram import dispatcher, simulated_update
from commute.usage import Blocked, Gateway


async def test_membership_and_owner_only(engine: AsyncEngine, uid: int) -> None:
    cfg = Settings(admin_id=uid, offline=False, google_routes_key=SecretStr("test"))
    auth = Access(cfg, engine)
    guest = uid + 1
    dp = dispatcher(
        Onboarding(engine, LocalGeocoder(Path("data/demo_addresses.json"))), access=auth
    )
    async with Bot("1:" + token_hex(16)) as bot:

        async def command(identity: int, value: str) -> str:
            result = await dp.feed_update(bot, simulated_update(identity, 1, value))
            return str(result.text)

        assert "Private" in await command(guest, "/start")
        assert str(guest) in await command(guest, "/id")
        assert "Private" in await command(guest, f"/approve {guest}")
        assert "approved" in await command(uid, f"/approve {guest}")
        assert "Owner" in await command(guest, "/usage")
        assert "home" in await command(guest, "/start")
        assert "Two-wheeler" in await command(uid, "/usage")
        assert "revoked" in await command(uid, f"/revoke {guest}")
        assert not await auth.allowed(guest)
        assert "Private" in await command(guest, "/settings")
        assert "permanent" in await command(uid, f"/revoke {uid}")


async def test_independent_and_shared_limits(engine: AsyncEngine, uid: int) -> None:
    cfg = Settings(
        admin_id=uid,
        offline=False,
        google_routes_key=SecretStr("fixture"),
        enterprise_limit=1,
        pro_limit=2,
        limits={ROUTES: Limits(minute=3, day=1, month=400)},
    )
    g = Gateway(cfg, engine)
    async with engine.begin() as conn:
        first, second = (
            await conn.scalars(
                insert(Commuter).returning(Commuter.id),
                [{"telegram_id": uid}, {"telegram_id": uid + 1}],
            )
        ).all()
    send = AsyncMock(return_value="ok")
    try:
        assert await g.call(ROUTES, send, user_id=first, sku="enterprise") == "ok"
        with pytest.raises(Blocked):
            await g.call(ROUTES, send, user_id=second, sku="enterprise")
        with pytest.raises(Blocked):
            await g.call(ROUTES, send, user_id=first, sku="pro")
        assert await g.call(ROUTES, send, user_id=second, sku="pro") == "ok"
        assert send.await_count == 2
        assert "1/1 today" in (await Access(cfg, engine).usage()).text
        with pytest.raises(Blocked):
            await g.call(ROUTES, send)
    finally:
        async with engine.begin() as conn:
            await conn.execute(delete(Attempt).where(Attempt.user_id.in_([first, second])))


async def test_personal_monthly_and_atomic_sku(engine: AsyncEngine, uid: int) -> None:
    cfg = Settings(
        admin_id=uid,
        offline=False,
        google_routes_key=SecretStr("fixture"),
        routes_monthly_limit=1,
        enterprise_limit=1,
        pro_limit=1,
    )
    gateway = Gateway(cfg, engine)
    async with engine.begin() as conn:
        ids = (
            await conn.scalars(
                insert(Commuter).returning(Commuter.id),
                [{"telegram_id": uid}, {"telegram_id": uid + 1}],
            )
        ).all()
    try:
        results = await asyncio.gather(
            *(gateway.reserve(ROUTES, user_id=i, sku="enterprise") for i in ids),
            return_exceptions=True,
        )
        assert sum(isinstance(r, Blocked) for r in results) == 1
        winner = ids[next(i for i, r in enumerate(results) if isinstance(r, int))]
        with pytest.raises(Blocked):
            await gateway.reserve(ROUTES, user_id=winner, sku="pro")
    finally:
        async with engine.begin() as conn:
            await conn.execute(delete(Attempt).where(Attempt.user_id.in_(ids)))
