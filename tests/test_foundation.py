import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from commute.config import Limits, Settings
from commute.database import Attempt, database
from commute.main import create_app
from commute.usage import Blocked, Gateway


def test_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> None:
    monkeypatch.chdir(str(tmp_path))
    monkeypatch.delenv("COMMUTE_OFFLINE", raising=False)
    monkeypatch.delenv("COMMUTE_LIMITS", raising=False)
    config = Settings(db_password=SecretStr("test-credential"))
    assert config.offline and not config.limits
    assert "test-credential" not in repr(config) + str(config.url())
    with pytest.raises(ValidationError):
        Limits(day=-1)


async def test_no_database() -> None:
    app = create_app(Settings(db_port=1, offline=True))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.get("/health/live")).json() == {"status": "alive", "offline": True}
        response = await client.get("/health/ready")
        assert response.status_code == 503
        assert "127.0.0.1" not in response.text


@pytest.mark.parametrize(("offline", "configured"), [(True, True), (False, False), (False, True)])
async def test_fail_closed(offline: bool, configured: bool) -> None:
    settings = Settings(
        db_port=1,
        offline=offline,
        limits={"mock": Limits(minute=1, day=1, month=1)} if configured else {},
    )
    engine = database(settings)
    send = AsyncMock()
    with pytest.raises(Blocked if offline or not configured else SQLAlchemyError):
        await Gateway(settings, engine).call("mock", send)
    send.assert_not_awaited()
    await engine.dispose()


@pytest.fixture
def local() -> Settings:
    settings = Settings(db_name="commute_test", offline=True)
    if not settings.db_password.get_secret_value():
        pytest.skip("Configure local PostgreSQL to run integration tests")
    return settings


async def test_ready(local: Settings) -> None:
    app = create_app(local)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.get("/health/ready")).status_code == 200


@pytest.mark.parametrize(
    "limit",
    [
        Limits(minute=1, day=5, month=5),
        Limits(minute=5, day=1, month=5),
        Limits(minute=5, day=5, month=1),
    ],
)
async def test_quota_race(local: Settings, limit: Limits) -> None:
    op = uuid4().hex
    local.offline = False
    local.limits = {op: limit}
    engine = database(local)
    gateway = Gateway(local, engine)
    send = AsyncMock(return_value="sample")
    results = await asyncio.gather(
        *(gateway.call(op, send) for _ in range(3)), return_exceptions=True
    )
    assert results.count("sample") == 1
    assert sum(isinstance(r, Blocked) for r in results) == 2
    send.assert_awaited_once()
    async with engine.connect() as conn:
        outcomes = await conn.scalars(select(Attempt.outcome).where(Attempt.operation == op))
        assert sorted(outcomes) == ["denied", "denied", "success"]
    await engine.dispose()


async def test_failure_consumes_quota(local: Settings) -> None:
    op = uuid4().hex
    local.offline = False
    local.limits = {op: Limits(minute=1, day=1, month=1)}
    engine = database(local)
    gateway = Gateway(local, engine)
    send = AsyncMock(side_effect=TimeoutError)
    with pytest.raises(TimeoutError):
        await gateway.call(op, send)
    with pytest.raises(Blocked):
        await gateway.call(op, send)
    send.assert_awaited_once()
    await engine.dispose()
