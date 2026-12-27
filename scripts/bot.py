import argparse
import asyncio
import logging
from pathlib import Path
from secrets import token_hex
from time import time_ns

from aiogram import Bot

from commute.config import Settings
from commute.database import database
from commute.onboarding import Onboarding, Reply
from commute.places import LocalGeocoder
from commute.telegram import POLL, SEND, dispatcher, poll, simulated_update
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
        dp = dispatcher(Onboarding(engine, LocalGeocoder(book)))
        async with Bot(secret) as bot:
            if live:
                await poll(bot, dp, Gateway(settings, engine))
            else:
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
    try:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(run(args.live))
    except (EOFError, KeyboardInterrupt):
        pass
    except Exception as exc:
        raise SystemExit(
            f"Bot stopped ({type(exc).__name__}). Check local configuration and migrations."
        ) from None
