import asyncio
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from secrets import token_hex
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from aiogram import Bot
from aiogram.types import BotCommandScopeAllPrivateChats, InlineKeyboardMarkup, Update
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from commute.briefings import Briefings, slots
from commute.config import Limits, Settings
from commute.database import Commuter, Notification, Preference
from commute.onboarding import Onboarding
from commute.places import LocalGeocoder
from commute.routing import RouteCommands, SampleRoutes
from commute.telegram import COMMANDS, POLL, dispatcher, keyboard, poll, sync_commands
from commute.usage import Blocked, Gateway

MONDAY = datetime(2030, 1, 7, 3, 7, tzinfo=UTC)
INDIA = ZoneInfo("Asia/Kolkata")


@pytest.fixture
async def profile(engine: AsyncEngine, uid: int) -> Onboarding:
    flow = Onboarding(engine, LocalGeocoder(Path("data/demo_addresses.json")))
    for seq, msg in enumerate(
        [
            "/start",
            "Sample Home",
            "yes",
            "Sample Office",
            "yes",
            "08:40",
            "18:00",
            "Two-wheeler",
            "Weekdays",
            "Skip",
            "Asia/Kolkata",
        ],
        1,
    ):
        await flow.receive(uid, seq, msg)
    return flow


def test_midnight_and_dst() -> None:
    pref = Preference(enabled=True, days=[0], morning=time(0, 10), morning_lead=30, evening_lead=30)
    sunday = MONDAY - timedelta(hours=9)
    plan = slots(pref, INDIA, sunday)
    assert len(plan) == 1 and plan[0].due.astimezone(INDIA).strftime("%a %H:%M") == "Sun 23:40"
    assert plan[0].day == MONDAY.date()
    zone = ZoneInfo("America/New_York")
    pref.days = [6]
    pref.morning = time(2, 30)
    assert not slots(pref, zone, datetime(2026, 3, 8, 6, tzinfo=UTC))
    pref.morning = time(1, 30)
    repeated = slots(pref, zone, datetime(2026, 11, 1, 5, tzinfo=UTC))
    assert len(repeated) == 1 and repeated[0].departure.hour == 5


async def test_due_and_restart(engine: AsyncEngine, uid: int, profile: Onboarding) -> None:
    sender = AsyncMock()
    provider = SampleRoutes()
    routes = RouteCommands(engine, provider, 0)
    now = MONDAY
    service = Briefings(engine, routes, sender, lambda: now)
    with patch.object(provider, "get_routes", wraps=provider.get_routes) as fetch:
        await asyncio.gather(service.tick(), service.tick())
        await Briefings(engine, routes, sender, lambda: now).tick()
        sender.assert_awaited_once()
        assert sender.await_args and sender.await_args.args[0] == uid
        assert fetch.await_args and fetch.await_count == 1
        trip = fetch.await_args.args[0]
        assert trip.departure == MONDAY + timedelta(minutes=3)
        reply = sender.await_args.args[1]
        assert "08:40" in reply.text
        markup = keyboard(reply)
        assert isinstance(markup, InlineKeyboardMarkup)
        assert len(markup.inline_keyboard) == 4
        assert [row[0].text for row in markup.inline_keyboard[:2]] == [
            "⭐ 1 · Sample B · Maps · auto route ↗",
            "2 · Sample A · Maps · auto route ↗",
        ]
        assert markup.inline_keyboard[2][0].text == "Refresh traffic"
        assert len(markup.inline_keyboard[2]) == 1
        assert markup.inline_keyboard[3][0].text == "Settings"
        now += timedelta(hours=9, minutes=20)
        await service.tick()
        assert sender.await_count == 2
        assert fetch.await_args.args[0].origin == trip.destination
        assert "18:00" in sender.await_args.args[1].text
    async with engine.connect() as conn:
        status = list(
            await conn.scalars(
                select(Notification.status).join(Commuter).where(Commuter.telegram_id == uid)
            )
        )
        assert status == ["sent", "sent"]


async def test_pause_leads_weekend_and_missed(
    engine: AsyncEngine, uid: int, profile: Onboarding
) -> None:
    sender = AsyncMock()
    now = MONDAY - timedelta(days=1)
    service = Briefings(engine, RouteCommands(engine, None), sender, lambda: now)
    await service.tick()
    await profile.receive(uid, 12, "/pause")
    now = MONDAY
    await service.tick()
    await profile.receive(uid, 13, "/resume")
    await profile.receive(uid, 14, "/edit morning_lead")
    invalid = await profile.receive(uid, 15, "0")
    assert invalid and "try again" in invalid.text
    settings = await profile.receive(uid, 16, "15")
    assert settings and "15 min before" in settings.text and "3 min before" in settings.text
    await service.tick()
    now += timedelta(minutes=21)
    await service.tick()
    sender.assert_not_awaited()
    now = MONDAY + timedelta(days=1, minutes=-10)
    await service.tick()
    sender.assert_awaited_once()
    assert sender.await_args and "08:40" in sender.await_args.args[1].text


async def test_two_independent_commutes(engine: AsyncEngine, uid: int, profile: Onboarding) -> None:
    for seq, msg in enumerate(
        [
            "/start",
            "Sample Home",
            "yes",
            "Sample Office",
            "yes",
            "08:30",
            "18:00",
            "Car",
            "Weekdays",
            "Skip",
            "Asia/Kolkata",
        ],
        1,
    ):
        await profile.receive(uid + 1, seq, msg)
    now = MONDAY - timedelta(minutes=11)
    send = AsyncMock()
    service = Briefings(engine, RouteCommands(engine, SampleRoutes(), 0), send, lambda: now)
    await service.tick()
    send.assert_not_awaited()
    now += timedelta(minutes=1)
    await service.tick()
    assert send.await_count == 1 and send.await_args and send.await_args.args[0] == uid + 1
    assert "08:30" in send.await_args.args[1].text
    now = MONDAY
    await service.tick()
    assert send.await_count == 2 and send.await_args and send.await_args.args[0] == uid
    now += timedelta(hours=9, minutes=20)
    await service.tick()
    await service.tick()
    assert send.await_count == 4
    assert {a.args[0] for a in send.await_args_list[-2:]} == {uid, uid + 1}
    assert all("18:00" in a.args[1].text for a in send.await_args_list[-2:])


async def test_callback_reminder(engine: AsyncEngine, uid: int, profile: Onboarding) -> None:
    sender = AsyncMock()
    await profile.receive(uid, 12, "/edit morning_lead")
    await profile.receive(uid, 13, "15")
    now = MONDAY - timedelta(minutes=12)
    routes = RouteCommands(engine, SampleRoutes(), 0)
    service = Briefings(engine, routes, sender, lambda: now)
    await service.tick()
    assert sender.await_args
    assert sender.await_args.args[1].can_remind
    ticket = sender.await_args.args[1].briefing_id
    assert "unavailable" in (await service.action(uid + 1, ticket, "settings")).text
    assert "Asia/Kolkata" in (await service.action(uid, ticket, "settings")).text
    assert "08:40" in (await service.action(uid, ticket, "refresh")).text
    dp = dispatcher(profile, routes, service)
    async with Bot("1:" + token_hex(16)) as bot:
        callback = Update.model_validate(
            {
                "update_id": 500,
                "callback_query": {
                    "id": "sample",
                    "from": {"id": uid, "first_name": "Test", "is_bot": False},
                    "chat_instance": "demo",
                    "data": f"trip:{ticket}:remind",
                    "message": {
                        "chat": {"id": uid, "type": "private"},
                        "message_id": 50,
                        "date": 123456789,
                    },
                },
            }
        )
        reply = await dp.feed_update(bot, callback)
        assert "10 minutes" in reply.text
    assert "already" in (await service.action(uid, ticket, "remind")).text
    now += timedelta(minutes=10)
    await Briefings(engine, routes, sender, lambda: now).tick()
    await service.tick()
    assert sender.await_count == 2 and "⏰" in sender.await_args.args[1].text
    now += timedelta(hours=1)
    assert "expired" in (await service.action(uid, ticket, "refresh")).text


async def test_no_retry_ambiguous_send(engine: AsyncEngine, uid: int, profile: Onboarding) -> None:
    sender = AsyncMock(side_effect=TimeoutError)
    service = Briefings(engine, RouteCommands(engine, None), sender, lambda: MONDAY)
    await service.tick()
    await service.tick()
    sender.assert_awaited_once()
    async with engine.connect() as conn:
        assert (
            await conn.scalar(
                select(Notification.status).join(Commuter).where(Commuter.telegram_id == uid)
            )
            == "unconfirmed"
        )


async def test_menu_sync(engine: AsyncEngine, uid: int) -> None:
    class TestGateway(Gateway):
        async def reserve(
            self, operation: str, *, user_id: int | None = None, sku: str | None = None
        ) -> int:
            op = f"{uid}.{operation}"
            self.settings.limits[op] = Limits(minute=10, day=10, month=10)
            return await super().reserve(op)

    gateway = TestGateway(Settings(db_name="commute_test", offline=False), engine)
    async with Bot("1:" + token_hex(16)) as bot:
        bound = [command.model_copy().as_(bot) for command in COMMANDS]
        get = AsyncMock(side_effect=[[], bound, bound])
        put = AsyncMock(return_value=True)
        with patch.object(bot, "get_my_commands", get), patch.object(bot, "set_my_commands", put):
            await sync_commands(bot, gateway)
            await sync_commands(bot, gateway)
        put.assert_awaited_once()
        assert put.await_args and isinstance(
            put.await_args.kwargs["scope"], BotCommandScopeAllPrivateChats
        )
        assert {"home", "office", "today", "pause", "resume"} <= {item.command for item in COMMANDS}


async def test_scheduler_recovers_pending(
    engine: AsyncEngine, uid: int, profile: Onboarding
) -> None:
    routes = RouteCommands(engine, None)
    sender = AsyncMock()
    pending = await Briefings(engine, routes, sender, lambda: MONDAY).enqueue(MONDAY)
    assert pending
    restarted = Briefings(engine, routes, sender, lambda: MONDAY + timedelta(seconds=35))
    scheduler = AsyncIOScheduler(timezone=UTC)
    done = asyncio.Event()

    async def run_tick() -> None:
        await restarted.tick()
        done.set()

    scheduler.add_job(run_tick, "date", run_date=datetime.now(UTC))
    scheduler.start()
    try:
        await asyncio.wait_for(done.wait(), timeout=5)
        sender.assert_awaited_once()
        assert sender.await_args and sender.await_args.args[0] == uid
    finally:
        scheduler.shutdown()
        await asyncio.sleep(0)


async def test_poll_recovers_after_budget_wait(engine: AsyncEngine, profile: Onboarding) -> None:
    gateway = Gateway(
        Settings(db_name="commute_test", limits={POLL: Limits(minute=1, day=1, month=1)}), engine
    )
    async with Bot("1:" + token_hex(16)) as bot:
        with (
            patch.object(
                gateway, "call", AsyncMock(side_effect=[Blocked(), asyncio.CancelledError()])
            ) as calls,
            patch("commute.telegram.asyncio.sleep", new_callable=AsyncMock) as sleep,
            pytest.raises(asyncio.CancelledError),
        ):
            await poll(bot, dispatcher(profile), gateway)
        sleep.assert_awaited_once_with(60)
        assert calls.await_count == 2
