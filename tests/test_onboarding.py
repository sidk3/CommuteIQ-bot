from collections.abc import AsyncIterator
from pathlib import Path
from secrets import randbits, token_hex
from unittest.mock import AsyncMock, patch

import pytest
from aiogram import Bot
from aiogram.types import ReplyKeyboardMarkup, Update
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine

from commute.config import Limits, Settings
from commute.database import Attempt, Commuter, Location, database
from commute.onboarding import Onboarding, Reply
from commute.places import LocalGeocoder, locate
from commute.telegram import POLL, SEND, dispatcher, keyboard, poll, simulated_update
from commute.usage import Blocked, Gateway

BOOK = LocalGeocoder(Path("data/demo_addresses.json"))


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


@pytest.mark.parametrize(
    "value",
    ["Unknown", "NaN, 10", "91, 78", "0,-181", "1,2,3", "", "(1,2", "1,2)", "(91, 0)", "(0, NaN)"],
)
async def test_bad_coordinates(value: str) -> None:
    with pytest.raises(ValueError):
        await locate(value, None, BOOK)


async def test_parenthesized_coordinates(engine: AsyncEngine, uid: int) -> None:
    flow = Onboarding(engine, BOOK)
    await flow.receive(uid, 1, "/start")
    reply = await flow.receive(uid, 2, " (12.3456789, -45.1234567) ")
    assert reply and "Confirm home" in reply.text
    await flow.receive(uid, 3, "Yes")
    async with engine.connect() as conn:
        point = (
            await conn.execute(
                select(Location.latitude, Location.longitude)
                .join(Commuter)
                .where(Commuter.telegram_id == uid, Location.kind == "home")
            )
        ).one()
        assert tuple(point) == (12.3456789, -45.1234567)


async def test_invalid_book_fallback(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    path = tmp_path / "bad.json"
    path.write_text("private-address", encoding="utf-8")
    provider = LocalGeocoder(path)
    assert "private-address" not in caplog.text
    assert (await locate("10,20", None, provider)).longitude == 20
    assert (await locate("", (1, 2), provider)).latitude == 1


async def test_conversation(engine: AsyncEngine, uid: int) -> None:
    dp = dispatcher(Onboarding(engine, BOOK))
    sequence = 0
    async with Bot("1:" + token_hex(16)) as bot:

        async def say(text: str) -> Reply:
            nonlocal sequence
            sequence += 1
            result = await dp.feed_update(bot, simulated_update(uid, sequence, text))
            assert isinstance(result, Reply)
            return result

        assert "/settings" in (await say("/help")).text
        markup = keyboard(await say("/start"))
        assert isinstance(markup, ReplyKeyboardMarkup) and markup.keyboard[0][0].request_location
        assert "unavailable" in (await say("Unknown")).text
        assert "Sample Home" in (await say("sample home")).text
        assert (await say("No")).location
        sequence += 1
        raw = simulated_update(uid, sequence, "").model_dump()
        raw["message"]["location"] = {"latitude": 17.2, "longitude": 78.1}
        update = Update.model_validate(raw)
        reply = await dp.feed_update(bot, update)
        assert "Shared pin" in reply.text
        assert await dp.feed_update(bot, update) is None

        # New dispatcher, new session factory and new database connections.
        await engine.dispose()
        dp = dispatcher(Onboarding(engine, BOOK))
        assert "Confirm home" in (await say("/start")).text
        assert "office" in (await say("Yes")).text
        assert "Confirm office" in (await say("Sample Office")).text
        assert "leave home" in (await say("yes")).text
        for bad, good in [
            ("25:00", "08:30"),
            ("9pm", "18:00"),
            ("Rocket", "Car"),
            ("Mon, Wrong", "Fri, Mon, Mon"),
            ("09:70", "09:30"),
            ("Invalid", "Asia/Kolkata"),
        ]:
            assert "try again" in (await say(bad)).text
            saved = await say(good)
        assert "Saved" in saved.text
        dp = dispatcher(Onboarding(engine, BOOK))
        assert "configured" in (await say("/start")).text
        summary = (await say("/settings")).text
        for value in ["08:30", "18:00", "Car", "Mon, Fri", "09:30", "Asia/Kolkata"]:
            assert value in summary
        assert "17.2" not in summary
        await say("/edit mode")
        await say("invalid")
        assert "Car" in (await say("/cancel")).text
        await say("/edit arrival")
        assert "Unset" in (await say("/skip")).text
        await say("/edit buffer")
        assert "try again" in (await say("121")).text
        assert "15 min" in (await say("15")).text
        await say("/edit home")
        await say("0,0")
        await say("/cancel")
        async with engine.connect() as conn:
            lat = await conn.scalar(
                select(Location.latitude)
                .join(Commuter)
                .where(Commuter.telegram_id == uid, Location.kind == "home")
            )
            assert lat == 17.2


async def test_isolation(engine: AsyncEngine, uid: int) -> None:
    flow = Onboarding(engine, BOOK)
    await flow.receive(uid, 1, "/start")
    await flow.receive(uid, 2, "10,20")
    await flow.receive(uid + 1, 1, "/start")
    other = await flow.receive(uid + 1, 2, "/settings")
    assert other and other.location and "10.000000" not in other.text
    dp = dispatcher(flow)
    async with Bot("1:" + token_hex(16)) as bot:
        for kind, chat in [("group", uid), ("private", uid + 1)]:
            raw = simulated_update(uid, 3, "yes").model_dump()
            raw["message"]["chat"] = {"id": chat, "type": kind}
            assert await dp.feed_update(bot, Update.model_validate(raw)) is None
    first = await flow.receive(uid, 3, "/start")
    assert first and "10.000000" in first.text


async def test_polling_metered_without_network(engine: AsyncEngine, uid: int) -> None:
    # Mock both Telegram calls. Isolate test counters so repeat runs have fresh quotas.
    class TestGateway(Gateway):
        async def reserve(self, operation: str) -> int:
            return await super().reserve(f"{uid}.{operation}")

    limits = {f"{uid}.{op}": Limits(minute=10, day=10, month=10) for op in [POLL, SEND]}
    gateway = TestGateway(Settings(db_name="commute_test", offline=False, limits=limits), engine)
    dp = dispatcher(Onboarding(engine, BOOK))
    incoming = AsyncMock(side_effect=[[simulated_update(uid, 1, "/start")], Blocked()])
    outgoing = AsyncMock()
    async with Bot("1:" + token_hex(16)) as bot:
        with (
            patch.object(bot, "get_updates", incoming),
            patch.object(bot, "send_message", outgoing),
        ):
            await poll(bot, dp, gateway)
        assert incoming.call_args.kwargs["offset"] == 2
        outgoing.assert_awaited_once()
        assert outgoing.call_args.args[0] == uid
        assert outgoing.call_args.kwargs["reply_markup"].keyboard[0][0].request_location
    async with engine.connect() as conn:
        operations = await conn.scalars(
            select(Attempt.operation).where(
                Attempt.operation.in_(limits.keys()), Attempt.outcome == "success"
            )
        )
        assert set(operations) == set(limits)
