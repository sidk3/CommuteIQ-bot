"""Provider-independent route selection and private chat commands."""

import re
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from math import ceil
from typing import Protocol
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from commute.database import Commuter, Location, Preference
from commute.geometry import Point as Point
from commute.geometry import via
from commute.notices import INDIA, POLICIES, Event, EventProvider, HolidayProvider, calendar, events
from commute.onboarding import Reply, parse_time
from commute.usage import Blocked

MAJOR = re.compile(
    r"\b(hwy|highway|nh\s?\d+|expressway|ring road|flyover|bridge|bypass|junction|main (road|rd)|metro|station|circle|mall|underpass|lake|hospital|university|airport|toll plaza)\b",
    re.I,
)


@dataclass(frozen=True)
class Trip:
    origin: Point
    destination: Point
    mode: str
    departure: datetime | None = None
    user_id: int | None = None


@dataclass(frozen=True)
class RouteStep:
    instruction: str
    from_start: int | None


@dataclass(frozen=True)
class Route:
    seconds: float
    meters: int
    static_seconds: float | None = None
    description: str = ""
    labels: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    landmarks: tuple[str, ...] = ()
    roads: tuple[str, ...] = ()
    steps: tuple[RouteStep, ...] = ()
    path: tuple[Point, ...] = ()
    alerts: tuple[Event, ...] = ()

    @property
    def closure(self) -> bool:
        return any(event.blocks(self.path) for event in self.alerts)


class Unavailable(Exception):
    """Only safe, user-facing messages belong here."""


class RoutingProvider(Protocol):
    @property
    def source(self) -> str: ...
    async def get_routes(self, trip: Trip) -> list[Route]: ...


class SampleRoutes:
    source = "OFFLINE SAMPLE - synthetic estimates"

    async def get_routes(self, trip: Trip) -> list[Route]:
        return [
            Route(
                1920,
                12000,
                1500,
                "Sample A",
                steps=(
                    RouteStep("Turn left onto Sample Road", 450),
                    RouteStep("Pass by Sample Hotel (on the right)", None),
                    RouteStep("Turn right onto Sample Bridge", 6700),
                ),
            ),
            Route(
                1680,
                13000,
                1560,
                "Sample B",
                steps=(
                    RouteStep("Turn right at Sample Junction", 600),
                    RouteStep("Continue on Sample Flyover", 3400),
                    RouteStep("Turn left onto Sample Avenue", 9200),
                ),
            ),
        ]


def directions(trip: Trip, anchors: tuple[Point, ...] = ()) -> str:
    params = {
        "api": "1",
        "origin": f"{trip.origin[0]},{trip.origin[1]}",
        "destination": f"{trip.destination[0]},{trip.destination[1]}",
        "travelmode": {"Car": "driving", "Two-wheeler": "two-wheeler"}[trip.mode],
    }
    if anchors:
        params["waypoints"] = "|".join(f"{lat:.6f},{lon:.6f}" for lat, lon in anchors)
    return "https://www.google.com/maps/dir/?" + urlencode(params)


def map_links(trip: Trip, ranked: list[Route]) -> tuple[tuple[str, str], ...]:
    links = []
    for i, (route, name) in enumerate(zip(ranked, route_names(ranked), strict=True), 1):
        anchors = via(route.path, [r.path for r in ranked if r is not route and r.path])
        kind = "Google Maps" if anchors or len(ranked) == 1 else "Maps · auto route"
        star = "⭐ " if i == 1 and not route.closure else ""
        label = name.removeprefix("Via ").removeprefix("Near ")
        if len(label) > 22 or label == f"Route {i}":
            label = f"{ceil(route.seconds / 60)} min"
        links.append((f"{star}{i} · {label} · {kind} ↗", directions(trip, anchors)))
    return tuple(links)


def rank(routes: list[Route]) -> list[Route]:
    return sorted(routes, key=lambda r: (r.closure, r.seconds, r.meters))


def route_names(routes: list[Route]) -> list[str]:
    def key(value: str) -> str:
        return re.sub(r"[^\w]+", " ", value.casefold()).strip()

    def descriptions(route: Route) -> list[str]:
        return [s.strip() for s in re.split(r" and | / ", route.description) if s.strip()]

    labels = []
    for index, route in enumerate(routes):
        shared = {
            key(name)
            for other in routes
            if other is not route
            for name in (*other.landmarks, *other.roads, *descriptions(other))
        }

        def distinct(names: tuple[str, ...], shared: set[str]) -> str | None:
            return max(
                (
                    n
                    for n in names
                    if key(n) not in shared and len(n) <= 42 and "unnamed" not in n.lower()
                ),
                key=lambda n: bool(MAJOR.search(n)),
                default=None,
            )

        place = distinct(route.landmarks, shared)
        road = distinct((*descriptions(route), *route.roads), shared)
        if (
            road
            and road not in descriptions(route)
            and not MAJOR.search(road)
            and route.description
        ):
            if not any(
                key(other.description) == key(route.description)
                for other in routes
                if other is not route
            ):
                road = None
        if road and (MAJOR.search(road) or not (place and MAJOR.search(place))):
            labels.append(f"Via {road}")
        elif place and (
            MAJOR.search(place) or re.search(r"\b(hotel|resort|park|temple|theatre)\b", place, re.I)
        ):
            labels.append(f"Near {place}")
        elif (
            route.description
            and len(route.description) <= 46
            and all(
                key(other.description) != key(route.description)
                for other in routes
                if other is not route
            )
        ):
            labels.append(f"Via {route.description}")
        else:
            labels.append(f"Route {index + 1}")
    return labels


def highlights(route: Route, routes: list[Route], name: str, limit: int = 4) -> list[str]:
    """Pick recognizable decision points, then restore their actual travel order."""
    other_steps = {
        step.instruction.casefold()
        for other in routes
        if other is not route
        for step in other.steps
    }
    focus = name.partition(" ")[2].casefold()
    candidates: dict[int, tuple[int, RouteStep]] = {}
    seen = set()
    found_turn = False
    for i, step in enumerate(route.steps):
        text = step.instruction
        key = text.casefold()
        if key in seen or len(text) > 88 or "unnamed road" in key:
            continue
        if not re.search(
            r"\b(onto|after|at|pass by|continue on|continue to|toward|exit|merge|roundabout|flyover|bridge|u-turn)\b",
            key,
        ):
            continue
        seen.add(key)
        score = 3 * int(key not in other_steps) + 5 * int(bool(focus) and focus in key)
        score += 5 * int(bool(MAJOR.search(text)))
        if key.startswith("pass by") and not MAJOR.search(text):
            score -= 5
        if key not in other_steps and re.search(r"\b(onto|exit|flyover|bridge|merge)\b", key):
            score += 4
            if other_steps and not found_turn and step.from_start is not None:
                # Keep the first named turn specific to this alternative in a short guide.
                score += 9
                found_turn = True
        score += 2 * int(
            bool(re.search(r"\b(after|at|pass by|exit|roundabout|flyover|bridge)\b", key))
        )
        candidates[i] = (score, step)
    if not candidates:
        return []
    # Start with the distinguishing turn, then favor cues spread across the trip.
    chosen: list[int] = []
    while len(chosen) < min(limit, len(candidates)):

        def priority(index: int) -> tuple[float, int]:
            spacing = min((abs(index - j) for j in chosen), default=0)
            return candidates[index][0] + min(6, spacing * 1.5), spacing

        chosen.append(max((i for i in candidates if i not in chosen), key=priority))
    result = []
    for index in sorted(chosen):
        cue = candidates[index][1]
        offset = cue.from_start
        if offset is None:
            prefix = ""
        elif offset == 0:
            prefix = "Start · "
        elif offset < 1000:
            prefix = f"{offset} m · "
        else:
            prefix = f"{offset / 1000:.1f} km · "
        result.append(f"› {prefix}{cue.instruction}")
    return result


def describe(routes: list[Route], start: datetime, *, detail_limit: int = 4) -> str:
    if not routes:
        return "No route returned for this trip."
    ranked = rank(routes)
    lines = []
    for i, (route, name) in enumerate(zip(ranked, route_names(ranked), strict=True)):
        arrival = (start.astimezone(UTC) + timedelta(seconds=route.seconds)).astimezone(
            start.tzinfo
        )
        marker = "⭐" if i == 0 and not route.closure else f"{i + 1}."
        guide = highlights(route, ranked, name, detail_limit)
        if i and not route.closure and ceil(route.seconds / 60) == ceil(ranked[0].seconds / 60):
            name += " · tied" if route.seconds == ranked[0].seconds else " · <1 min slower"
        elif i and route.seconds > ranked[0].seconds:
            name += f" · +{ceil((route.seconds - ranked[0].seconds) / 60)} min"
        eta = arrival.strftime("%H:%M" if arrival.date() == start.date() else "%a %H:%M")
        line = f"{marker} {name}\n{ceil(route.seconds / 60)} min · {route.meters / 1000:.1f} km · Arrive ~{eta}"
        if route.closure:
            line += "\n⛔ Reported closure on or beside this route"
        for alert in route.alerts:
            line += "\n" + alert.label()
        if route.description and route.description not in name and len(route.description) <= 90:
            line += f"\nMain roads · {route.description}"
        if route.static_seconds is not None and route.seconds - route.static_seconds >= 120:
            line += (
                f"\nTraffic +{round((route.seconds - route.static_seconds) / 60)} min vs. baseline"
            )
        if guide:
            line += "\n" + "\n".join(guide)
        lines.append(line)
    lines.extend(dict.fromkeys(w for r in routes for w in r.warnings))
    return "\n\n".join(lines)


def departure_today(now: datetime, value: str) -> datetime:
    target = datetime.combine(now.date(), parse_time(value), tzinfo=now.tzinfo)
    utc = target.astimezone(UTC)
    if (
        utc <= now.astimezone(UTC)
        or utc.astimezone(now.tzinfo) != target
        or target.utcoffset() != target.replace(fold=1).utcoffset()
    ):
        raise ValueError
    return target


class RouteCommands:
    def __init__(
        self,
        engine: AsyncEngine,
        provider: RoutingProvider | None,
        cooldown: int = 120,
        *,
        holidays: HolidayProvider | None = None,
        local_events: EventProvider | None = None,
    ):
        self.sessions = async_sessionmaker(engine)
        self.provider = provider
        self.cooldown = cooldown
        self.holidays = holidays or calendar()
        self.events = local_events or events()

    def skipped(self, day: date, timezone: str, policy: str) -> bool:
        return timezone in INDIA and any(h.skips(policy) for h in self.holidays.get_holidays(day))

    def calendar_reply(self, day: date, pref: Preference, argument: str) -> Reply:
        choice = argument.strip().lower()
        if choice in POLICIES:
            pref.holiday_policy = choice
        lines = [
            "India · Telangana",
            POLICIES.get(pref.holiday_policy, "Keep all scheduled briefings"),
            "",
        ]
        links: dict[str, str] = {}
        for offset in range(366):
            current = day + timedelta(days=offset)
            for h in self.holidays.get_holidays(current):
                skip = " · skip" if h.skips(pref.holiday_policy) else ""
                lines.append(f"{current:%d %b} · {h.name} ({h.kind}){skip}")
                links[h.source] = str(h.url)
            if len(lines) >= 8:
                break
        if not self.holidays.covered(day) or len(lines) < 8:
            lines.append("Regional dates incomplete. Check your work calendar.")
        lines.extend(
            [
                "",
                "Change automatic briefings",
                "/holidays national · skip national only",
                "/holidays telangana · also skip state closures",
                "/holidays notify · keep all",
                "Manual /home and /office always available.",
            ]
        )
        if choice and choice not in POLICIES:
            lines.insert(0, "Choose national, telangana or notify.")
        return Reply(
            "\n".join(lines), sources=tuple((f"{key} ↗", url) for key, url in links.items())
        )

    async def receive(
        self,
        identity: int,
        message_id: int | None,
        command: str,
        argument: str,
        *,
        scheduled: datetime | None = None,
    ) -> Reply | None:
        show_coverage = scheduled is not None or command == "/today"
        async with self.sessions.begin() as session:
            user = await session.scalar(
                select(Commuter).where(Commuter.telegram_id == identity).with_for_update()
            )
            if (
                not user
                or (user.step != "done" and not (scheduled and user.editing))
                or not user.timezone
            ):
                return Reply("Finish setup with /start or cancel an edit with /cancel.")
            if message_id is not None:
                if message_id <= user.last_message:
                    return None
                user.last_message = message_id
            pref = await session.get(Preference, user.id)
            now = datetime.now(ZoneInfo(user.timezone))
            if command == "/holidays" and pref:
                if user.timezone not in INDIA:
                    return Reply("Holiday coverage is available for India only.")
                return self.calendar_reply(now.date(), pref, argument)
            if not pref or pref.mode not in ("Car", "Two-wheeler"):
                return Reply("Traffic estimates currently support Car and Two-wheeler only.")
            departure = scheduled.astimezone(now.tzinfo) if scheduled else None
            if scheduled and not pref.enabled:
                return None
            day = (departure or now).date()
            holidays = self.holidays.get_holidays(day) if user.timezone in INDIA else ()
            if scheduled and self.skipped(day, user.timezone, pref.holiday_policy):
                return None
            holiday_note = " · ".join(f"{h.name} ({h.kind})" for h in holidays)
            sources = {h.source: str(h.url) for h in holidays}
            if user.timezone in INDIA and not self.holidays.covered(day):
                holiday_note += (" · " if holiday_note else "") + "Regional dates unavailable"
            if command == "/today":
                if argument:
                    return Reply("Use /today alone or specify /office HH:MM or /home HH:MM.")
                if self.skipped(day, user.timezone, pref.holiday_policy):
                    return Reply(
                        f"{holiday_note}\nBriefings skipped. Use /office or /home now, or /holidays to change.",
                        sources=tuple(sources.items()),
                    )
                if now.weekday() not in (pref.days or []):
                    return Reply("No usual commute today. Use /office or /home for a trip now.")
                if pref.morning and now.time() < pref.morning:
                    command, argument = "/office", pref.morning.strftime("%H:%M")
                elif pref.evening and now.time() < pref.evening:
                    command, argument = "/home", pref.evening.strftime("%H:%M")
                else:
                    return Reply(
                        "No remaining scheduled departure today. Use /office or /home to leave now."
                    )
            if argument:
                try:
                    departure = departure_today(now, argument)
                except ValueError:
                    return Reply(
                        "Choose an unambiguous future time today in HH:MM, or omit it to leave now."
                    )
            points = {
                p.kind: (p.latitude, p.longitude)
                for p in await session.scalars(select(Location).where(Location.user_id == user.id))
            }
            if len(points) != 2 or points["home"] == points["office"]:
                return Reply("Check your two distinct locations in /settings.")
            dest = "office" if command == "/office" else "home"
            origin = "home" if dest == "office" else "office"
            trip = Trip(points[origin], points[dest], pref.mode, departure, user.id)
            if self.provider is not None:
                previous = user.last_office_check if dest == "office" else user.last_home_check
                if previous:
                    wait = self.cooldown - (now.astimezone(UTC) - previous).total_seconds()
                    if wait > 0:
                        return Reply(
                            f"Please wait {ceil(wait)} seconds before checking this direction again."
                        )
                if dest == "office":
                    user.last_office_check = now
                else:
                    user.last_home_check = now
        # Close the transaction before any network request.
        icon = "🛵" if trip.mode == "Two-wheeler" else "🚗"
        heading = f"{icon} {origin.title()} → {dest.title()} · {(departure or now):%H:%M %Z}"
        if holiday_note:
            heading += f"\n📅 {holiday_note}"
        link = directions(trip)

        def fallback(message: str) -> Reply:
            coverage = "\nEvent matching unavailable" if show_coverage else ""
            return Reply(
                f"{heading}\n{message}{coverage}", directions=link, sources=tuple(sources.items())
            )

        if not self.provider:
            return fallback(
                "Traffic estimates are not configured. Open Google Maps for directions."
            )
        try:
            routes = await self.provider.get_routes(trip)
        except Blocked:
            return fallback("Route checks are offline or at their request limit.")
        except Unavailable as exc:
            return fallback(str(exc))
        notices = self.events.get_events(now)
        ranked = rank(
            [
                replace(
                    route,
                    alerts=tuple(
                        sorted(
                            (
                                e
                                for e in notices
                                if e.relevant(route.path, departure or now, route.seconds)
                            ),
                            key=lambda e: not e.blocks(route.path),
                        )[:2]
                    ),
                )
                for route in routes
            ]
        )
        for route in ranked:
            for event in route.alerts:
                sources[f"{event.name} · {event.source}"] = str(event.url)
        footer = self.provider.source
        if len(ranked) > 1:
            footer += "\nMaps may recalculate or show a via point as a stop."
        if show_coverage:
            footer += "\n" + (
                "Events · selected notices only"
                if any(e.start <= (departure or now) + timedelta(hours=24) for e in notices)
                and ranked
                and all(r.path for r in ranked)
                else "Local event coverage unavailable"
            )
        if routes and trip.mode == "Two-wheeler":
            footer += "\nTwo-wheeler beta · Sidewalks, footpaths or cycle paths may be missing."
        if any(r.steps for r in routes):
            heading += "\nHighlights · distances from start"
        for limit in (3, 2, 1, 0):
            body = describe(ranked, departure or now, detail_limit=limit)
            result = f"{heading}\n\n{body}\n\n{footer}"
            if len(result.encode("utf-16-le")) <= 8000:
                return Reply(
                    result,
                    directions=link,
                    map_links=map_links(trip, ranked),
                    sources=tuple((f"{k[:54]} ↗", v) for k, v in sources.items()),
                )
        return Reply(
            "Route details are too long to display safely. Check Google Maps.", directions=link
        )
