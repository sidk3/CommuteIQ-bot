import argparse
import asyncio
import logging
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from secrets import token_hex
from time import time_ns

import httpx
from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from commute.access import Access
from commute.backup import daily_backup
from commute.briefings import Briefings
from commute.config import Settings
from commute.database import database
from commute.google_routes import GoogleRoutes
from commute.onboarding import Onboarding, Reply
from commute.places import LocalGeocoder
from commute.routing import RouteCommands, RoutingProvider, SampleRoutes
from commute.telegram import (
    POLL,
    SEND,
    dispatcher,
    poll,
    send_reply,
    simulated_update,
    sync_commands,
)
from commute.usage import Gateway


async def run(live: bool) -> None:
    settings = Settings()
    if live:
        secret = settings.telegram_token.get_secret_value()
        if settings.offline or not secret or settings.db_name != "commute_dev":
            raise SystemExit("Live mode requires opt-in, a Telegram token and commute_dev.")
        for op in (POLL, SEND):
            limits = settings.limits.get(op)
            if not limits or not all((limits.minute, limits.day, limits.month)):
                raise SystemExit(f"Set positive budgets for {op}.")
        book = settings.address_book
    else:
        settings.offline = True
        settings.db_name = "commute_test"
        secret = "1:" + token_hex(16)
        book = Path("data/demo_addresses.json")
    engine = database(settings)
    try:
        async with Bot(secret) as bot, httpx.AsyncClient(trust_env=False) as client:
            gateway = Gateway(settings, engine)
            provider: RoutingProvider | None = None
            if not live:
                provider = SampleRoutes()
            elif settings.google_routes_key.get_secret_value().strip():
                provider = GoogleRoutes(gateway, client)
            flow = Onboarding(engine, LocalGeocoder(book))
            routes = RouteCommands(engine, provider, settings.route_cooldown_seconds if live else 0)
            if live:
                access = Access(settings, engine)
                briefings = Briefings(
                    engine, routes, partial(send_reply, bot, gateway), access=access
                )
                dp = dispatcher(flow, routes, briefings, access)
                try:
                    await sync_commands(bot, gateway)
                    await sync_commands(bot, gateway, access.admin)
                    logging.getLogger("commute").info('{"event":"menu_verified"}')
                except Exception as exc:
                    logging.warning('{"event":"menu_sync_failed","type":"%s"}', type(exc).__name__)
                scheduler = AsyncIOScheduler(timezone=UTC)
                scheduler.add_job(
                    daily_backup,
                    "interval",
                    hours=1,
                    next_run_time=datetime.now(UTC),
                    coalesce=True,
                    max_instances=1,
                )
                scheduler.add_job(
                    briefings.tick,
                    "interval",
                    seconds=30,
                    next_run_time=datetime.now(UTC),
                    coalesce=True,
                    max_instances=1,
                    misfire_grace_time=60,
                )
                scheduler.start()
                logging.getLogger("commute").info('{"event":"scheduler_started"}')
                try:
                    await poll(bot, dp, gateway)
                finally:
                    scheduler.shutdown(wait=False)
            else:
                dp = dispatcher(flow, routes)
                print("Offline demo in commute_test. Use sample data only. Type /start or /quit.")
                while True:
                    text = input("> ")
                    if text.strip() == "/quit":
                        return
                    reply = await dp.feed_update(bot, simulated_update(-1, time_ns(), text))
                    if isinstance(reply, Reply):
                        print(reply.text)
                        if reply.choices:
                            print(" / ".join(reply.choices))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(format="%(message)s", level=logging.WARNING)
    logging.getLogger("commute").setLevel(logging.INFO)
    try:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(run(args.live))
    except (EOFError, KeyboardInterrupt):
        pass
    except Exception as exc:
        raise SystemExit(
            f"Bot stopped ({type(exc).__name__}). Check local configuration and migrations."
        ) from None
