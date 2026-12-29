"""One-time operator tools. No network activity on import or during preparation."""

import asyncio
import json
import re
from argparse import ArgumentParser
from pathlib import Path
from secrets import token_urlsafe

import httpx
from aiogram import Bot
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from sqlalchemy import Connection, create_engine, func, inspect, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from commute.backup import ROOT, backup
from commute.config import Settings
from commute.database import Base, Commuter
from commute.hosted import Hosted, secure_url
from commute.main import SCHEMA_REVISION
from commute.telegram import sync_commands
from commute.usage import Gateway

ENV = ROOT / ".local" / "vercel.env"


def target_uri(path: Path) -> str:
    values = dotenv_values(path)
    explicit = values.get("COMMUTE_HOSTED_URL")
    if explicit:
        return explicit
    # Only use the direct connection on the intended Neon branch.
    direct = values.get("DATABASE_URL_UNPOOLED")
    if values.get("NEON_BRANCH") == "production" and direct:
        return direct
    raise SystemExit("Set COMMUTE_HOSTED_URL or link the Neon production branch first.")


def prepare(local: Settings, destination: Path, uri: str) -> None:
    # Deliberate allowlist. Never export local database credentials or the address book.
    values = {
        "HOSTED_URL": uri,
        "WEBHOOK_SECRET": token_urlsafe(32),
        "CRON_SECRET": token_urlsafe(32),
        "TELEGRAM_TOKEN": local.telegram_token.get_secret_value(),
        "GOOGLE_ROUTES_KEY": local.google_routes_key.get_secret_value(),
        "ADMIN_ID": str(local.admin_id or ""),
        "OFFLINE": str(local.offline).lower(),
        "LIMITS": json.dumps(local.model_dump()["limits"], separators=(",", ":")),
        "ROUTES_MONTHLY_LIMIT": str(local.routes_monthly_limit),
        "ENTERPRISE_LIMIT": str(local.enterprise_limit),
        "PRO_LIMIT": str(local.pro_limit),
        "ROUTE_COOLDOWN_SECONDS": str(local.route_cooldown_seconds),
    }
    if any("\n" in item or "\r" in item for item in values.values()):
        raise ValueError("Unexpected multiline setting")
    config = Hosted.model_validate(
        {k.lower(): v for k, v in values.items()} | {"limits": local.limits}
    )
    config.check_live()
    secure_url(config.hosted_url)
    destination.parent.mkdir(mode=0o700, exist_ok=True)
    with destination.open("x", encoding="utf-8") as output:
        output.writelines(f"COMMUTE_{key}={value}\n" for key, value in values.items())


def migrate(target: Connection, revision: str = "head") -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["connection"] = target
    command.upgrade(config, revision)


def transfer(source: Connection, target: Connection, owner: int) -> None:
    if inspect(target).get_table_names():
        raise ValueError("Use a new empty target database")
    if source.scalar(text("SELECT version_num FROM alembic_version")) != SCHEMA_REVISION:
        raise ValueError("Migrate the source database first")
    if not source.scalar(select(Commuter.id).where(Commuter.telegram_id == owner)):
        raise ValueError("Missing owner profile")
    migrate(target)
    for table in Base.metadata.sorted_tables:
        rows = source.execute(select(table)).mappings()
        count = 0
        for batch in rows.partitions(500):
            target.execute(table.insert(), [dict(row) for row in batch])
            count += len(batch)
        if count != target.scalar(select(func.count()).select_from(table)):
            raise RuntimeError("Row count mismatch")
        if table.name in {"commuter", "api_attempt", "notification"} and count:
            target.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), max(id)) FROM {table.name}"
                )
            )


def copy_local(config: Hosted) -> None:
    local = Settings()
    if local.db_name != "commute_dev" or not config.admin_id:
        raise ValueError("Local live database and owner required")
    backup()
    source = create_engine(local.url(), isolation_level="REPEATABLE READ", hide_parameters=True)
    destination = create_engine(secure_url(config.hosted_url), hide_parameters=True)
    try:
        with source.connect() as conn, destination.begin() as target:
            transfer(conn, target, config.admin_id)
    finally:
        source.dispose()
        destination.dispose()


async def probe(config: Hosted, base: str, client: httpx.AsyncClient) -> None:
    health = await client.get(
        base + "/health/ready",
        headers={"Authorization": "Bearer " + config.cron_secret.get_secret_value()},
    )
    if health.status_code != 204:
        raise RuntimeError("Production database or scheduler authentication unavailable")
    response = await client.post(
        base + "/telegram",
        json={},
        headers={"X-Telegram-Bot-Api-Secret-Token": config.webhook_secret.get_secret_value()},
    )
    if response.status_code != 400:
        raise RuntimeError("Production webhook authentication failed")


async def switch(config: Hosted, base: str, enable: bool) -> None:
    if not re.fullmatch(r"https://[a-z0-9-]+[.]vercel[.]app", base):
        raise ValueError("Use the stable production HTTPS origin without a trailing slash")
    if enable:
        async with httpx.AsyncClient(trust_env=False, timeout=25) as client:
            await probe(config, base, client)
    engine = create_async_engine(
        secure_url(config.hosted_url, asynchronous=True), hide_parameters=True
    )
    try:
        gateway = Gateway(config, engine)
        async with Bot(config.telegram_token.get_secret_value()) as bot:
            url = base + "/telegram"
            before = await gateway.call("telegram.getWebhookInfo", bot.get_webhook_info)
            if before.url and before.url != url:
                raise RuntimeError("Another webhook is active")
            if enable:
                await sync_commands(bot, gateway)
                await sync_commands(bot, gateway, config.admin_id)
                await gateway.call(
                    "telegram.setWebhook",
                    lambda: bot.set_webhook(
                        url,
                        secret_token=config.webhook_secret.get_secret_value(),
                        allowed_updates=["message", "callback_query"],
                        max_connections=1,
                        drop_pending_updates=False,
                    ),
                )
            elif before.url:
                await gateway.call(
                    "telegram.deleteWebhook", lambda: bot.delete_webhook(drop_pending_updates=False)
                )
            after = await gateway.call("telegram.getWebhookInfo", bot.get_webhook_info)
            if after.url != (url if enable else ""):
                raise RuntimeError("Webhook readback failed")
    finally:
        await engine.dispose()


def main() -> None:
    parser = ArgumentParser()
    parser.add_argument("action", choices=("prepare", "copy", "upgrade", "enable", "disable"))
    parser.add_argument("--origin", default="")
    parser.add_argument(
        "--revision", default="head", help="Target Alembic revision for staged upgrades"
    )
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(Settings(), ENV, target_uri(ROOT / ".env"))
        print("Created private .local/vercel.env for Production only.")
        return
    config = Hosted.model_validate(
        {
            k.removeprefix("COMMUTE_").lower(): (
                json.loads(v) if k == "COMMUTE_LIMITS" and v else v
            )
            for k, v in dotenv_values(ENV).items()
        }
    )
    config.check_live()
    if args.action == "copy":
        copy_local(config)
    elif args.action == "upgrade":
        with create_engine(secure_url(config.hosted_url), hide_parameters=True).begin() as target:
            migrate(target, args.revision)
    else:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(switch(config, args.origin, args.action == "enable"))
    print(f"{args.action} verified.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(
            f"Cutover failed ({type(exc).__name__}). Check configuration and deployment."
        ) from None
