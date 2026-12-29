import re
from dataclasses import dataclass
from datetime import time
from zoneinfo import available_timezones

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from commute.database import Commuter, Location, Preference
from commute.places import Geocoder, Place, locate

DAYS = "Mon Tue Wed Thu Fri Sat Sun".split()
MODES = ("Car", "Two-wheeler", "Transit", "Walking", "Cycling")
ZONES = available_timezones()
STEPS = ("home", "office", "morning", "evening", "mode", "days", "arrival", "timezone")
HELP = (
    "/start - set up or continue\n/settings - view preferences\n"
    "/office - home to office\n/home - office to home\n/today - next commute today\n"
    "/pause - stop briefings\n/resume - restart briefings\n"
    "/holidays - upcoming dates and briefing preferences\n"
    "Add a future time today, e.g. /home 18:00. Route checks share your endpoints with Google Maps when enabled.\n"
    "/edit field - change a saved preference\n/cancel - cancel an edit\n"
    "/help - show commands"
)


@dataclass(frozen=True)
class Reply:
    text: str
    choices: tuple[str, ...] = ()
    location: bool = False
    directions: str | None = None
    briefing_id: int | None = None
    map_links: tuple[tuple[str, str], ...] = ()
    sources: tuple[tuple[str, str], ...] = ()


PROMPTS = {
    "home": Reply(
        "Where is home? Share a pin, type latitude, longitude or a saved address.", location=True
    ),
    "office": Reply(
        "Where is your office? Share a pin, type latitude, longitude or a saved address.",
        location=True,
    ),
    "morning": Reply("When do you leave home? Use 24-hour HH:MM, e.g. 08:30."),
    "evening": Reply("When do you leave the office? Use 24-hour HH:MM, e.g. 18:00."),
    "mode": Reply("How do you usually travel?", MODES),
    "days": Reply(
        "Which days do you work? Use Mon, Wed, Fri or choose a preset.", ("Weekdays", "Every day")
    ),
    "arrival": Reply("Desired office arrival time? Enter HH:MM or Skip.", ("Skip",)),
    "timezone": Reply(
        "Which IANA time zone? For Hyderabad choose Asia/Kolkata.", ("Asia/Kolkata",)
    ),
    "buffer": Reply("How many buffer minutes? Enter 0 to 120."),
    "morning_lead": Reply("Minutes before leaving home? Enter 1 to 180.", ("15", "30", "45", "60")),
    "evening_lead": Reply("Minutes before leaving work? Enter 1 to 180.", ("15", "30", "45", "60")),
}


def parse_time(value: str) -> time:
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
        raise ValueError
    return time.fromisoformat(value)


def working_days(value: str) -> list[int]:
    if value in ("weekdays", "every day"):
        return list(range(5 if value == "weekdays" else 7))
    parts = value.replace(",", " ").title().split()
    if not parts:
        raise ValueError
    return sorted({DAYS.index(day) for day in parts})


def apply_answer(user: Commuter, pref: Preference, text: str) -> None:
    value = text.casefold()
    match user.step:
        case "morning":
            pref.morning = parse_time(text)
        case "evening":
            pref.evening = parse_time(text)
        case "arrival":
            pref.arrival = None if value in ("skip", "/skip") else parse_time(text)
        case "mode":
            mode = next((m for m in MODES if m.casefold() == value), None)
            if not mode:
                raise ValueError
            pref.mode = mode
        case "days":
            pref.days = working_days(value)
        case "timezone":
            if text not in ZONES or len(text) > 100:
                raise ValueError
            user.timezone = text
        case "buffer":
            if not re.fullmatch("[0-9]{1,3}", text) or int(text) > 120:
                raise ValueError
            pref.buffer_minutes = int(text)
        case "morning_lead" | "evening_lead":
            if not re.fullmatch("[0-9]{1,3}", text) or not 1 <= int(text) <= 180:
                raise ValueError
            if user.step == "morning_lead":
                pref.morning_lead = int(text)
            else:
                pref.evening_lead = int(text)
        case _:
            raise ValueError


def prompt(user: Commuter) -> Reply:
    if user.pending:
        place = Place.model_validate(user.pending)
        return Reply(
            f"Confirm {user.step} - {place.name}\n{place.latitude:.6f}, {place.longitude:.6f}",
            ("Yes", "No"),
        )
    if user.step == "done":
        return Reply("Your commute is configured. Use /settings to view or change it.")
    return PROMPTS[user.step]


def summary(user: Commuter, pref: Preference) -> Reply:
    def clock(t: time | None) -> str:
        return t.strftime("%H:%M") if t else "Unset"

    def alert(t: time | None, lead: int) -> str:
        if not t:
            return "Unset"
        minutes = t.hour * 60 + t.minute - lead
        hour, minute = divmod(minutes % 1440, 60)
        return f"{hour:02d}:{minute:02d}" + (" previous day" if minutes < 0 else "")

    days = ", ".join(DAYS[d] for d in pref.days or [])
    return Reply(
        f"Home and office confirmed\nLeave home {clock(pref.morning)} | Leave office {clock(pref.evening)}\n"
        f"{pref.mode} | {days}\nArrival target {clock(pref.arrival)} | Buffer {pref.buffer_minutes} min\n"
        f"{user.timezone}\n\nBriefings {'on' if pref.enabled else 'paused'}\n"
        f"Holidays · {pref.holiday_policy} · /holidays\n"
        f"Office · {alert(pref.morning, pref.morning_lead)} ({pref.morning_lead} min before)\n"
        f"Home · {alert(pref.evening, pref.evening_lead)} ({pref.evening_lead} min before)\n\n"
        f"Use /edit followed by one of these fields\n{', '.join(PROMPTS)}"
    )


class Onboarding:
    def __init__(self, engine: AsyncEngine, geocoder: Geocoder):
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        self.geocoder = geocoder

    async def receive(
        self, identity: int, message_id: int, text: str, pin: tuple[float, float] | None = None
    ) -> Reply | None:
        text = text.strip()
        command = text.split(maxsplit=1)[0].partition("@")[0].lower() if text else ""
        if command == "/help":
            return Reply(HELP)
        async with self.sessions.begin() as session:
            if command == "/start":
                await session.execute(
                    insert(Commuter).values(telegram_id=identity).on_conflict_do_nothing()
                )
            user = await session.scalar(
                select(Commuter).where(Commuter.telegram_id == identity).with_for_update()
            )
            if not user:
                return Reply("Send /start to set up your commute.")
            if message_id <= user.last_message:
                return None
            user.last_message = message_id
            pref = await session.get(Preference, user.id)
            if pref is None:
                pref = Preference(user_id=user.id)
                session.add(pref)
            if command == "/start":
                return prompt(user)
            if command in ("/pause", "/resume"):
                pref.enabled = command == "/resume"
                return Reply(
                    "Automatic briefings resumed."
                    if pref.enabled
                    else "Briefings paused. Use /resume to restart. Manual routes still work."
                )
            if command == "/settings":
                return summary(user, pref) if user.step == "done" or user.editing else prompt(user)
            if command == "/cancel" and user.editing:
                user.pending = None
                user.editing = False
                user.step = "done"
                return summary(user, pref)
            if command == "/edit" and (user.step == "done" or user.editing):
                field = text.partition(" ")[2].strip().lower()
                if field not in PROMPTS:
                    return summary(user, pref)
                user.step = field
                user.pending = None
                user.editing = True
                return prompt(user)
            if command.startswith("/") and not (command == "/skip" and user.step == "arrival"):
                return Reply(HELP)
            if user.step == "done":
                return prompt(user)
            if user.step in ("home", "office"):
                response = await self.location(session, user, text, pin)
                if response:
                    return response
            else:
                try:
                    apply_answer(user, pref, text)
                except ValueError:
                    question = prompt(user)
                    return Reply("Please try again. " + question.text, question.choices)
            if user.editing or user.step == "timezone":
                user.editing = False
                user.step = "done"
                return Reply("Saved. " + summary(user, pref).text)
            user.step = STEPS[STEPS.index(user.step) + 1]
            return prompt(user)

    async def location(
        self, session: AsyncSession, user: Commuter, text: str, pin: tuple[float, float] | None
    ) -> Reply | None:
        if user.pending is None:
            try:
                place = await locate(text, pin, self.geocoder)
            except (ValueError, OSError):
                return Reply(
                    "Location unavailable. Share a pin or enter valid latitude, longitude.",
                    location=True,
                )
            user.pending = place.model_dump()
            return prompt(user)
        if text.casefold() == "no":
            user.pending = None
            return prompt(user)
        if text.casefold() != "yes":
            return prompt(user)
        place = Place.model_validate(user.pending)
        await session.merge(
            Location(
                user_id=user.id,
                kind=user.step,
                display_name=place.name,
                latitude=place.latitude,
                longitude=place.longitude,
            )
        )
        user.pending = None
        return None
