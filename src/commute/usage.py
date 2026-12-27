"""One call per attempt. Callers must disable transport-level retries."""

import asyncio
from collections.abc import Awaitable, Callable
from time import monotonic
from typing import TypeVar

from sqlalchemy import insert, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from commute.config import ROUTES, Settings
from commute.database import Attempt

T = TypeVar("T")


class Blocked(Exception):
    """Offline or over budget."""


class Gateway:
    def __init__(self, settings: Settings, engine: AsyncEngine):
        self.settings = settings
        self.engine = engine

    async def reserve(
        self, operation: str, *, user_id: int | None = None, sku: str | None = None
    ) -> int:
        limits = self.settings.budget(operation)
        if self.settings.offline or not limits:
            raise Blocked
        if operation == ROUTES and (not user_id or sku not in ("enterprise", "pro")):
            raise Blocked
        async with self.engine.begin() as conn:
            # Serialize reservations across workers. Commit before any network I/O.
            await conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:op))"), {"op": operation}
            )
            row = (
                await conn.execute(
                    text("""
                SELECT count(*) FILTER (WHERE personal AND started >= statement_timestamp() - interval '1 minute'),
                       count(*) FILTER (WHERE personal AND started >= date_trunc('day', statement_timestamp(), 'UTC')),
                       count(*) FILTER (WHERE personal AND started >= date_trunc('month', statement_timestamp(), 'UTC')),
                       count(*) FILTER (WHERE sku IS NULL OR sku=:sku)
                FROM (SELECT started,sku,(user_id IS NOT DISTINCT FROM CAST(:uid AS bigint)) AS personal
                FROM api_attempt
                WHERE operation = :op AND outcome <> 'denied'
                  AND started >= statement_timestamp() - interval '31 days') AS attempts
            """),
                    {"op": operation, "uid": user_id, "sku": sku},
                )
            ).one()
            denied = row[0] >= limits.minute or row[1] >= limits.day or row[2] >= limits.month
            if operation == ROUTES:
                cap = (
                    self.settings.enterprise_limit
                    if sku == "enterprise"
                    else self.settings.pro_limit
                )
                denied = denied or row[3] >= cap
            result = await conn.scalar(
                insert(Attempt)
                .values(
                    operation=operation,
                    user_id=user_id,
                    sku=sku,
                    started=text("statement_timestamp()"),
                    outcome="denied" if denied else "reserved",
                )
                .returning(Attempt.id)
            )
        if denied or result is None:
            raise Blocked
        return int(result)

    async def call(
        self,
        operation: str,
        send: Callable[[], Awaitable[T]],
        *,
        timeout: float = 10,
        user_id: int | None = None,
        sku: str | None = None,
    ) -> T:
        attempt = (
            await self.reserve(operation, user_id=user_id, sku=sku)
            if operation == ROUTES
            else await self.reserve(operation)
        )
        start = monotonic()
        outcome = "failed"
        try:
            async with asyncio.timeout(timeout):
                value = await send()
            outcome = "success"
            return value
        finally:
            elapsed = int((monotonic() - start) * 1000)
            async with self.engine.begin() as conn:
                await conn.execute(
                    update(Attempt)
                    .where(Attempt.id == attempt)
                    .values(outcome=outcome, latency_ms=elapsed)
                )
