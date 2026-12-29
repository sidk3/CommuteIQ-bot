"""Rebuild schedules from local departure preferences on every tick."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from commute.access import Access
from commute.database import Commuter, Notification, Preference
from commute.onboarding import Reply, summary
from commute.routing import RouteCommands

logger = logging.getLogger(__name__)
GRACE = timedelta(minutes=5)
Sender = Callable[[int, Reply], Awaitable[None]]


@dataclass(frozen=True)
class Slot:
    day: date
    direction: str
    due: datetime
    departure: datetime


def slots(pref: Preference, zone: ZoneInfo, now: datetime) -> list[Slot]:
    if not pref.enabled:
        return []
    today = now.astimezone(zone).date()
    result = []
    for day in (today, today + timedelta(days=1)):
        if day.weekday() not in (pref.days or []):
            continue
        for direction, clock, lead in (
            ("office", pref.morning, pref.morning_lead),
            ("home", pref.evening, pref.evening_lead),
        ):
            if clock is None:
                continue
            wall = datetime.combine(day, clock)
            departure = wall.replace(tzinfo=zone, fold=0).astimezone(UTC)
            # Skip nonexistent local times. Use the first occurrence of repeated times.
            if departure.astimezone(zone).replace(tzinfo=None) != wall:
                continue
            result.append(Slot(day, direction, departure - timedelta(minutes=lead), departure))
    return result


def utcnow() -> datetime:
    return datetime.now(UTC)


class Briefings:
    def __init__(
        self,
        engine: AsyncEngine,
        routes: RouteCommands,
        send: Sender,
        clock: Callable[[], datetime] = utcnow,
        access: Access | None = None,
    ):
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        self.routes = routes
        self.send = send
        self.clock = clock
        self.access = access

    async def enqueue(self, now: datetime) -> list[int]:
        async with self.sessions.begin() as session:
            profiles = await session.execute(
                select(Commuter, Preference)
                .join(Preference)
                .where(
                    Preference.enabled,
                    Commuter.telegram_id > 0,
                    (Commuter.step == "done") | Commuter.editing,
                )
            )
            for user, pref in profiles:
                if self.access and not await self.access.allowed(user.telegram_id):
                    continue
                if not user.timezone:
                    continue
                for slot in slots(pref, ZoneInfo(user.timezone), now):
                    if slot.due <= now < min(slot.departure, slot.due + GRACE):
                        if self.routes.skipped(slot.day, user.timezone, pref.holiday_policy):
                            continue
                        await session.execute(
                            insert(Notification)
                            .values(
                                user_id=user.id,
                                day=slot.day,
                                direction=slot.direction,
                                kind="briefing",
                                scheduled_for=slot.due,
                                departure=slot.departure,
                                status="pending",
                            )
                            .on_conflict_do_nothing()
                        )
            return list(
                await session.scalars(
                    select(Notification.id)
                    .where(Notification.status == "pending", Notification.scheduled_for <= now)
                    .order_by(Notification.scheduled_for)
                )
            )

    async def tick(self) -> bool:
        try:
            pending = await self.enqueue(self.clock())
        except Exception as exc:
            logger.warning('{"event":"schedule_unavailable","type":"%s"}', type(exc).__name__)
            return False
        success = True
        for ticket in pending:
            try:
                await self.deliver(ticket)
            except Exception as exc:
                logger.warning('{"event":"briefing_failed","type":"%s"}', type(exc).__name__)
                success = False
        return success

    async def eligible(
        self, session: AsyncSession, note: Notification
    ) -> tuple[int, ZoneInfo] | None:
        now = self.clock()
        if not note.scheduled_for <= now < min(note.scheduled_for + GRACE, note.departure):
            return None
        pair = (
            await session.execute(
                select(Commuter, Preference)
                .join(Preference)
                .where(
                    Commuter.id == note.user_id,
                    (Commuter.step == "done") | Commuter.editing,
                    Preference.enabled,
                )
                .execution_options(populate_existing=True)
            )
        ).first()
        if not pair or not pair[0].timezone:
            return None
        user, pref = pair
        if self.routes.skipped(note.day, user.timezone, pref.holiday_policy):
            return None
        if self.access and not await self.access.allowed(user.telegram_id):
            return None
        zone = ZoneInfo(user.timezone)
        if any(
            s.direction == note.direction
            and s.departure == note.departure
            and (note.kind == "reminder" or s.due == note.scheduled_for)
            for s in slots(pref, zone, now)
        ):
            return user.telegram_id, zone
        return None

    async def deliver(self, ticket: int) -> None:
        # Lock only this occurrence during preparation. A crash rolls back to pending.
        async with self.sessions.begin() as session:
            note = await session.scalar(
                select(Notification)
                .where(Notification.id == ticket, Notification.status == "pending")
                .with_for_update(skip_locked=True)
            )
            if not note:
                return
            profile = await self.eligible(session, note)
            if not profile:
                note.status = "skipped"
                return
            identity, zone = profile
            title = "Office" if note.direction == "office" else "Home"
            when = note.departure.astimezone(zone)
            if note.kind == "reminder":
                reply = Reply(
                    f"⏰ {title} trip · Depart {when:%H:%M %Z}\n/{note.direction} for traffic now."
                )
            else:
                details = await self.routes.receive(
                    identity, None, "/" + note.direction, "", scheduled=note.departure
                )
                if not details or not await self.eligible(session, note):
                    note.status = "skipped"
                    return
                header = (
                    "🌅 Morning briefing" if note.direction == "office" else "🌇 Evening briefing"
                )
                if not details.text.startswith(("🛵", "🚗")):
                    header += f" · Leave at {when:%H:%M %Z}"
                reply = replace(
                    details,
                    briefing_id=ticket,
                    can_remind=self.clock() + timedelta(minutes=10) < note.departure,
                    text=header + "\n" + details.text,
                )
            # Persist intent before sending. Never replay a possibly delivered message.
            note.status = "sending"
        try:
            await self.send(identity, reply)
        except Exception:
            async with self.sessions.begin() as session:
                await session.execute(
                    update(Notification)
                    .where(Notification.id == ticket)
                    .values(status="unconfirmed")
                )
            raise
        async with self.sessions.begin() as session:
            await session.execute(
                update(Notification)
                .where(Notification.id == ticket)
                .values(status="sent", sent_at=self.clock())
            )
        logger.info('{"event":"notification_sent"}')

    async def action(self, identity: int, ticket: int, action: str) -> Reply:
        async with self.sessions.begin() as session:
            row = (
                await session.execute(
                    select(Notification, Commuter, Preference)
                    .join(Commuter, Commuter.id == Notification.user_id)
                    .join(Preference, Preference.user_id == Commuter.id)
                    .where(
                        Notification.id == ticket,
                        Commuter.telegram_id == identity,
                        Notification.kind == "briefing",
                        Notification.status.in_(["sending", "sent"]),
                    )
                )
            ).first()
            if not row:
                return Reply("This briefing is unavailable.")
            note, user, pref = row
            if action == "settings":
                return summary(user, pref)
            now = self.clock()
            if (
                not pref.enabled
                or now >= note.departure
                or not user.timezone
                or self.routes.skipped(note.day, user.timezone, pref.holiday_policy)
                or not any(
                    s.direction == note.direction and s.departure == note.departure
                    for s in slots(pref, ZoneInfo(user.timezone), now)
                )
            ):
                return Reply("Briefing paused or expired. Try /today.")
            if action == "remind":
                due = now + timedelta(minutes=10)
                if due >= note.departure:
                    return Reply("Departure is less than 10 minutes away.")
                created = await session.scalar(
                    insert(Notification)
                    .values(
                        user_id=user.id,
                        day=note.day,
                        direction=note.direction,
                        kind="reminder",
                        scheduled_for=due,
                        departure=note.departure,
                        status="pending",
                    )
                    .on_conflict_do_nothing()
                    .returning(Notification.id)
                )
                return Reply(
                    "Reminder set for 10 minutes from now."
                    if created
                    else "Reminder already scheduled."
                )
            if action != "refresh":
                return Reply("Unknown action.")
        refreshed = await self.routes.receive(
            identity, None, "/" + note.direction, "", scheduled=note.departure
        )
        return refreshed or Reply("Route unavailable.")
