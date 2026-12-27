"""Provider-independent route selection and private chat commands."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Protocol
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from commute.database import Commuter, Location, Preference
from commute.onboarding import Reply, parse_time
from commute.usage import Blocked

Point = tuple[float, float]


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


def directions(trip: Trip) -> str:
    params = {
        "api": "1",
        "origin": f"{trip.origin[0]},{trip.origin[1]}",
        "destination": f"{trip.destination[0]},{trip.destination[1]}",
        "travelmode": {"Car": "driving", "Two-wheeler": "two-wheeler"}[trip.mode],
    }
    return "https://www.google.com/maps/dir/?" + urlencode(params)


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
        place = next((p for p in route.landmarks if key(p) not in shared), None)
        road = next(
            (
                r
                for r in (*descriptions(route), *route.roads)
                if key(r) not in shared and len(r) <= 42
            ),
            None,
        )
        if place:
            labels.append(f"Near {place}")
        elif road:
            labels.append(f"Via {road}")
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
    ranked = sorted(routes, key=lambda r: (r.seconds, r.meters))
    lines = []
    for i, (route, name) in enumerate(zip(ranked, route_names(ranked), strict=True)):
        arrival = (start.astimezone(UTC) + timedelta(seconds=route.seconds)).astimezone(
            start.tzinfo
        )
        marker = "⭐" if i == 0 else f"{i + 1}."
        guide = highlights(route, ranked, name, detail_limit)
        if i and ceil(route.seconds / 60) == ceil(ranked[0].seconds / 60):
            name += " · tied" if route.seconds == ranked[0].seconds else " · <1 min slower"
        eta = arrival.strftime("%H:%M" if arrival.date() == start.date() else "%a %H:%M")
        line = f"{marker} {name}\n{ceil(route.seconds / 60)} min · {route.meters / 1000:.1f} km · Arrive ~{eta}"
        if route.static_seconds is not None and route.seconds - route.static_seconds >= 120:
            line += (
                f"\nTraffic +{round((route.seconds - route.static_seconds) / 60)} min vs. baseline"
            )
        if guide:
            line += "\n" + "\n".join(guide)
        elif route.description and route.description not in name and len(route.description) <= 90:
            line += f"\nVia {route.description}"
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
    def __init__(self, engine: AsyncEngine, provider: RoutingProvider | None, cooldown: int = 120):
        self.sessions = async_sessionmaker(engine)
        self.provider = provider
        self.cooldown = cooldown

    async def receive(
        self,
        identity: int,
        message_id: int | None,
        command: str,
        argument: str,
        *,
        scheduled: datetime | None = None,
    ) -> Reply | None:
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
            if not pref or pref.mode not in ("Car", "Two-wheeler"):
                return Reply("Traffic estimates currently support Car and Two-wheeler only.")
            now = datetime.now(ZoneInfo(user.timezone))
            departure = scheduled.astimezone(now.tzinfo) if scheduled else None
            if scheduled and not pref.enabled:
                return None
            if command == "/today":
                if argument:
                    return Reply("Use /today alone or specify /office HH:MM or /home HH:MM.")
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
        link = directions(trip)
        if not self.provider:
            return Reply(
                "Traffic estimates are not configured. Open Google Maps for directions.",
                directions=link,
            )
        try:
            routes = await self.provider.get_routes(trip)
        except Blocked:
            return Reply("Route checks are offline or at their request limit.", directions=link)
        except Unavailable as exc:
            return Reply(str(exc), directions=link)
        footer = self.provider.source
        if routes and trip.mode == "Two-wheeler":
            footer += "\nTwo-wheeler beta · Sidewalks, footpaths or cycle paths may be missing."
        if any(r.steps for r in routes):
            heading += "\nHighlights · distances from start"
        for limit in (4, 3, 2, 1, 0):
            body = describe(routes, departure or now, detail_limit=limit)
            result = f"{heading}\n\n{body}\n\n{footer}"
            if len(result.encode("utf-16-le")) <= 8000:
                return Reply(result, directions=link)
        return Reply(
            "Route details are too long to display safely. Check Google Maps.", directions=link
        )
