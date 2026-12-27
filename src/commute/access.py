"""Private bot membership and owner-only metering."""

from sqlalchemy import delete, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from commute.config import ROUTES, Settings
from commute.database import Approved
from commute.onboarding import Reply


class Access:
    def __init__(self, settings: Settings, engine: AsyncEngine):
        if not settings.admin_id:
            raise ValueError("Set COMMUTE_ADMIN_ID")
        self.admin = settings.admin_id
        self.settings = settings
        self.sessions = async_sessionmaker(engine)

    async def allowed(self, identity: int) -> bool:
        if identity == self.admin:
            return True
        async with self.sessions() as session:
            return await session.get(Approved, identity) is not None

    async def guard(self, identity: int, command: str, argument: str) -> Reply | None:
        if command == "/id":
            return Reply(f"Your Telegram ID is {identity}. Share it privately with the bot owner.")
        if identity != self.admin:
            if not await self.allowed(identity):
                return Reply("Private bot. Send /id and ask the owner to approve your ID.")
            if command in ("/approve", "/revoke", "/usage"):
                return Reply("Owner access required.")
            return None
        if command == "/usage":
            return await self.usage()
        if command == "/help":
            from commute.onboarding import HELP

            return Reply(HELP + "\n\nOwner commands\n/usage · /approve ID · /revoke ID")
        if command not in ("/approve", "/revoke"):
            return None
        if not argument.isdecimal() or len(argument) > 16 or not 0 < int(argument) < 2**52:
            return Reply(f"Use {command} followed by a Telegram user ID.")
        target = int(argument)
        if target == self.admin:
            return Reply("The owner's access is permanent.")
        async with self.sessions.begin() as session:
            if command == "/approve":
                await session.execute(
                    insert(Approved).values(telegram_id=target).on_conflict_do_nothing()
                )
                return Reply("Access approved. They can now send /start.")
            await session.execute(delete(Approved).where(Approved.telegram_id == target))
            return Reply("Access revoked. Scheduled checks and bot access are suspended.")

    async def usage(self) -> Reply:
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    text("""
                SELECT c.telegram_id,
                    count(*) FILTER (WHERE a.outcome <> 'denied' AND a.started>=date_trunc('day',now(),'UTC')),
                    count(*) FILTER (WHERE a.outcome <> 'denied')
                FROM commuter c LEFT JOIN api_attempt a ON a.user_id=c.id AND a.operation=:op
                    AND a.started>=date_trunc('month',now(),'UTC')
                WHERE c.telegram_id=:admin OR EXISTS (SELECT 1 FROM approved p WHERE p.telegram_id=c.telegram_id)
                GROUP BY c.telegram_id ORDER BY c.telegram_id LIMIT 20
            """),
                    {"op": ROUTES, "admin": self.admin},
                )
            ).all()
            sku = (
                await session.execute(
                    text("""
                SELECT count(*) FILTER (WHERE sku='enterprise' OR sku IS NULL),
                       count(*) FILTER (WHERE sku='pro' OR sku IS NULL),
                       count(*) FILTER (WHERE sku IS NULL)
                FROM api_attempt WHERE operation=:op AND outcome<>'denied'
                  AND started>=now()-interval '31 days'
            """),
                    {"op": ROUTES},
                )
            ).one()
        limits = self.settings.budget(ROUTES)
        if not limits:
            return Reply("Google Routes disabled.")
        lines = ["Routes · UTC day / month"]
        for identity, daily, monthly in rows:
            name = "You" if identity == self.admin else f"User {identity}"
            lines.append(f"{name} · {daily}/{limits.day} today · {monthly}/{limits.month} month")
        lines.extend(
            [
                "",
                "Shared · rolling 31 days",
                f"Two-wheeler · {sku[0]}/{self.settings.enterprise_limit}",
                f"Car · {sku[1]}/{self.settings.pro_limit}",
            ]
        )
        if sku[2]:
            lines.append(f"{sku[2]} unclassified included in both safeguards.")
        lines.append("Local attempts, including failures. Google billing may differ.")
        return Reply("\n".join(lines))
