import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from commute.config import Settings
from commute.database import database
from commute.usage import Gateway

logger = logging.getLogger("uvicorn.error")
SCHEMA_REVISION = "0009"


def public_home() -> HTMLResponse:
    """An application liveness response. No database or provider calls."""
    return HTMLResponse(
        Path(__file__).with_name("index.html").read_text(encoding="utf-8"),
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; frame-ancestors 'none'",
        },
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    engine = database(config)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.gateway = Gateway(config, engine)
        logger.info(json.dumps({"event": "startup", "offline": config.offline}))
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="Smart Commute Assistant",
        lifespan=lifespan,
        swagger_ui_oauth2_redirect_url=None,
        docs_url=None,
        redoc_url=None,
    )

    app.add_api_route("/", public_home, methods=["GET", "HEAD"])

    @app.get("/health/live")
    async def live() -> dict[str, str | bool]:
        return {"status": "alive", "offline": config.offline}

    @app.get("/health/ready")
    async def ready() -> dict[str, str]:
        try:
            async with asyncio.timeout(5), engine.connect() as conn:
                revision = await conn.scalar(text("SELECT version_num FROM alembic_version"))
                await conn.execute(text("SELECT id FROM api_attempt LIMIT 0"))
                if revision != SCHEMA_REVISION:
                    raise SQLAlchemyError()
        except (SQLAlchemyError, OSError, TimeoutError):
            logger.warning(json.dumps({"event": "database_unready"}))
            raise HTTPException(503, "Database unavailable or migration required") from None
        return {"status": "ready"}

    return app
