"""Request-scoped Telegram and scheduler handlers for an HTTPS deployment."""

import logging
import os
import re
from hmac import compare_digest

import certifi
import httpx
from aiogram import Bot
from aiogram.types import Update
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import SecretStr, ValidationError
from pydantic_settings import SettingsConfigDict
from sqlalchemy import URL, delete, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from commute.access import Access
from commute.briefings import Briefings
from commute.config import ROUTES, Settings
from commute.database import WebhookReceipt
from commute.google_routes import GoogleRoutes
from commute.main import SCHEMA_REVISION, public_home
from commute.onboarding import Onboarding, Reply
from commute.places import LocalGeocoder
from commute.routing import RouteCommands
from commute.telegram import SEND, dispatcher, process, send_reply
from commute.usage import Gateway

logger = logging.getLogger(__name__)


def secure_url(secret: SecretStr, *, asynchronous: bool = False) -> URL:
    url = make_url(secret.get_secret_value())
    if (
        url.drivername not in {"postgres", "postgresql"}
        or not url.host
        or not url.username
        or not url.password
        or not url.database
        or not re.fullmatch(r"[A-Za-z0-9.-]+", url.host)
        or set(url.query) - {"sslmode", "channel_binding"}
    ):
        raise ValueError("Expected a direct PostgreSQL URI")
    return url.set(
        drivername="postgresql+psycopg_async" if asynchronous else "postgresql+psycopg",
        query={
            **url.query,
            "connect_timeout": "8",
            "sslmode": "verify-full",
            "sslrootcert": certifi.where(),
        },
    )


class Hosted(Settings):
    model_config = SettingsConfigDict(env_file=None)
    hosted_url: SecretStr = SecretStr("")
    webhook_secret: SecretStr = SecretStr("")
    cron_secret: SecretStr = SecretStr("")

    def check_live(self) -> None:
        limits = self.budget(SEND)
        if (
            self.offline
            or not self.admin_id
            or not self.telegram_token.get_secret_value()
            or not limits
            or not all((limits.minute, limits.day, limits.month))
        ):
            raise ValueError("Configure live Telegram, owner and send limits")
        secrets = [self.webhook_secret.get_secret_value(), self.cron_secret.get_secret_value()]
        if secrets[0] == secrets[1] or not all(
            re.fullmatch(r"[A-Za-z0-9_-]{32,256}", key) for key in secrets
        ):
            raise ValueError("Use independent random webhook and cron secrets")


def authorize(request: Request, header: str, expected: str) -> None:
    supplied = request.headers.getlist(header)
    if len(supplied) != 1 or not compare_digest(supplied[0].encode(), expected.encode()):
        raise HTTPException(403, "Forbidden")


async def claim(engine: AsyncEngine, sequence: int) -> bool:
    async with engine.begin() as conn:
        await conn.execute(
            delete(WebhookReceipt).where(
                WebhookReceipt.received < text("now() - interval '48 hours'")
            )
        )
        receipt = await conn.scalar(
            insert(WebhookReceipt)
            .values(update_id=sequence)
            .on_conflict_do_nothing()
            .returning(WebhookReceipt.update_id)
        )
        return receipt is not None


def hosted_app(config: Hosted, engine: AsyncEngine) -> FastAPI:
    config.check_live()
    app = FastAPI(openapi_url=None, redirect_slashes=False)
    app.add_api_route("/", public_home, methods=["GET", "HEAD"])

    @app.get("/health/live")
    async def live() -> Response:
        return Response(
            '{"service":"CommuteIQ","status":"ok"}',
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )

    gateway = Gateway(config, engine)
    access = Access(config, engine)
    flow = Onboarding(engine, LocalGeocoder(config.address_book))

    async def run(update: Update | None) -> Response:
        try:
            async with (
                Bot(config.telegram_token.get_secret_value()) as bot,
                httpx.AsyncClient(trust_env=False) as client,
            ):
                provider = GoogleRoutes(gateway, client) if config.budget(ROUTES) else None
                routes = RouteCommands(engine, provider, config.route_cooldown_seconds)

                async def deliver(identity: int, reply: Reply) -> None:
                    await send_reply(bot, gateway, identity, reply)

                schedule = Briefings(engine, routes, deliver, access=access)
                if update is None:
                    if not await schedule.tick():
                        return Response(status_code=503)
                elif await claim(engine, update.update_id):
                    dp = dispatcher(flow, routes, schedule, access)
                    await process(bot, dp, gateway, update, pace=False)
            return Response(status_code=204)
        except Exception as exc:
            logger.warning('{"event":"handler_failed","type":"%s"}', type(exc).__name__)
            return Response(status_code=503)

    @app.post("/telegram")
    async def telegram(request: Request) -> Response:
        authorize(
            request, "x-telegram-bot-api-secret-token", config.webhook_secret.get_secret_value()
        )
        try:
            update = Update.model_validate_json(await request.body())
        except ValidationError:
            raise HTTPException(400, "Invalid update") from None
        return await run(update)

    @app.post("/briefings")
    async def briefings(request: Request) -> Response:
        authorize(request, "authorization", "Bearer " + config.cron_secret.get_secret_value())
        return await run(None)

    @app.get("/health/ready")
    async def ready(request: Request) -> Response:
        authorize(request, "authorization", "Bearer " + config.cron_secret.get_secret_value())
        try:
            async with engine.connect() as conn:
                version = await conn.scalar(text("SELECT version_num FROM alembic_version"))
                await conn.execute(text("SELECT update_id FROM webhook_receipt LIMIT 0"))
            return Response(status_code=204 if version == SCHEMA_REVISION else 503)
        except Exception:
            return Response(status_code=503)

    return app


def production_app() -> FastAPI:
    # A preview or unconfigured deployment cannot access the live bot.
    if os.getenv("VERCEL_ENV") != "production" or not os.getenv("COMMUTE_HOSTED_URL"):
        return FastAPI(openapi_url=None)
    try:
        config = Hosted()
        engine = create_async_engine(
            secure_url(config.hosted_url, asynchronous=True),
            poolclass=NullPool,
            hide_parameters=True,
        )
        return hosted_app(config, engine)
    except Exception:
        raise RuntimeError("Check production settings") from None
