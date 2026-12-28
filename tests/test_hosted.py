import asyncio
from pathlib import Path
from secrets import randbits
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from aiogram import Bot
from dotenv import dotenv_values
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine

from commute.config import Limits, Settings
from commute.cutover import migrate, prepare, probe, switch, target_uri, transfer
from commute.hosted import Hosted, hosted_app, production_app, secure_url
from commute.telegram import SEND, simulated_update

URI = "postgresql://example:p%40ss@db.example.org/sample?sslmode=require"
TOKEN = "123456:" + "z" * 36
AUTH = {"X-Telegram-Bot-Api-Secret-Token": "a" * 36}
CRON = {"Authorization": "Bearer " + "b" * 36}


def config(owner: int) -> Hosted:
    return Hosted(
        admin_id=owner,
        hosted_url=SecretStr(URI),
        offline=False,
        telegram_token=SecretStr(TOKEN),
        webhook_secret=SecretStr("a" * 36),
        cron_secret=SecretStr("b" * 36),
        limits={SEND: Limits(minute=1000, day=5000, month=20000)},
    )


async def test_authentication_and_cron(engine: AsyncEngine, uid: int) -> None:
    settings = config(uid)
    app = hosted_app(settings, engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test"
    ) as client:
        for path in ("/telegram", "/briefings"):
            assert (await client.post(path, content=b"bad")).status_code == 403
        assert (await client.get("/health/ready")).status_code == 403
        assert (await client.post("/telegram", headers=CRON)).status_code == 403
        assert (await client.post("/briefings", headers=AUTH)).status_code == 403
        await probe(settings, "https://test", client)
        with patch("commute.hosted.Briefings.tick", new_callable=AsyncMock) as tick:
            tick.return_value = True
            assert (await client.post("/briefings", headers=CRON)).status_code == 204
            tick.return_value = False
            assert (await client.post("/briefings", headers=CRON)).status_code == 503
            assert tick.await_count == 2


async def test_repeated_telegram_delivery(engine: AsyncEngine, uid: int) -> None:
    app = hosted_app(config(uid), engine)
    payload = simulated_update(uid, uid, "/id").model_dump_json(by_alias=True, exclude_none=True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test"
    ) as client:
        with patch.object(Bot, "send_message", new_callable=AsyncMock) as send:
            results = await asyncio.gather(
                *[client.post("/telegram", content=payload, headers=AUTH) for _ in range(3)]
            )
            assert [r.status_code for r in results] == [204] * 3
            send.assert_awaited_once()
            assert send.await_args and send.await_args.args[0] == uid


def test_neon_direct_production_only(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("NEON_BRANCH=dev\nDATABASE_URL_UNPOOLED=dev\n")
    with pytest.raises(SystemExit):
        target_uri(env)
    env.write_text("NEON_BRANCH=production\nDATABASE_URL=pooled\n")
    with pytest.raises(SystemExit):
        target_uri(env)
    env.write_text("NEON_BRANCH=production\nDATABASE_URL=pooled\nDATABASE_URL_UNPOOLED=direct\n")
    assert target_uri(env) == "direct"
    env.write_text("COMMUTE_HOSTED_URL=preferred\n" + env.read_text())
    assert target_uri(env) == "preferred"


def test_export_and_production_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = config(1)
    settings.db_password = SecretStr("never-copy-me")
    target = tmp_path / "vercel.env"
    prepare(settings, target, URI)
    assert "never-copy-me" not in target.read_text()
    with pytest.raises(FileExistsError):
        prepare(settings, target, URI)
    for name, value in dotenv_values(target).items():
        assert value is not None
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert not production_app().routes
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert len(production_app().routes) == 3
    settings.cron_secret = settings.webhook_secret
    with pytest.raises(ValueError):
        settings.check_live()
    url = secure_url(settings.hosted_url)
    assert url.query["sslmode"] == "verify-full" and url.password == "p@ss"
    with pytest.raises(ValueError):
        secure_url(SecretStr(URI + "&host=elsewhere"))


def test_atomic_transfer() -> None:
    settings = Settings(db_name="commute_test")
    if not settings.db_password.get_secret_value():
        pytest.skip("Local PostgreSQL required")
    sync = create_engine(settings.url(), hide_parameters=True)
    try:
        # Two isolated schemas, both rolled back at connection close.
        with sync.connect() as source, sync.connect() as target:
            for conn in (source, target):
                schema = "sample_" + str(randbits(48))
                conn.execute(text(f"CREATE SCHEMA {schema}"))
                conn.execute(text(f"SET LOCAL search_path TO {schema}"))
            migrate(source)
            source.execute(
                text(
                    "INSERT INTO commuter(id,telegram_id,step,editing,last_message) VALUES(123,1,'home',false,1)"
                )
            )
            source.execute(
                text(
                    "INSERT INTO api_attempt(operation,user_id,outcome) VALUES('mock',123,'success')"
                )
            )
            transfer(source, target, 1)
            assert target.scalar(text("SELECT user_id FROM api_attempt")) == 123
            assert target.scalar(text("SELECT nextval('commuter_id_seq')")) == 124
            with pytest.raises(ValueError):
                transfer(source, target, 1)
    finally:
        sync.dispose()


async def test_activation_requires_probe_and_preserves_updates(
    engine: AsyncEngine, uid: int
) -> None:
    from aiogram.types import WebhookInfo

    settings = config(uid)
    origin = "https://test.vercel.app"
    with (
        patch("commute.cutover.create_async_engine", return_value=engine),
        patch("commute.cutover.probe", new_callable=AsyncMock) as check,
        patch("commute.cutover.sync_commands", new_callable=AsyncMock),
        patch.object(Bot, "get_webhook_info", new_callable=AsyncMock) as read,
        patch.object(Bot, "set_webhook", new_callable=AsyncMock) as register,
        patch.object(Bot, "delete_webhook", new_callable=AsyncMock) as remove,
    ):
        check.side_effect = RuntimeError
        with pytest.raises(RuntimeError):
            await switch(settings, origin, True)
        read.assert_not_awaited()
        check.side_effect = None
        inactive = WebhookInfo(url="", has_custom_certificate=False, pending_update_count=1)
        active = inactive.model_copy(update={"url": origin + "/telegram"})
        read.side_effect = [inactive, active, active, inactive]
        for name in ("getWebhookInfo", "setWebhook", "deleteWebhook"):
            settings.limits["telegram." + name] = Limits(minute=1000, day=5000, month=20000)
        await switch(settings, origin, True)
        register.assert_awaited_once_with(
            active.url,
            secret_token="a" * 36,
            allowed_updates=["message", "callback_query"],
            max_connections=1,
            drop_pending_updates=False,
        )
        await switch(settings, origin, False)
        remove.assert_awaited_once_with(drop_pending_updates=False)
