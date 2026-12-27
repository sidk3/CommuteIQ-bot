"""Provider-independent route selection and private chat commands."""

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


@dataclass(frozen=True)
class Route:
    seconds: float
    meters: int
    static_seconds: float | None = None
    description: str = ""
    labels: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


class Unavailable(Exception):
    """Only safe, user-facing messages belong here."""


class RoutingProvider(Protocol):
    @property
    def source(self) -> str: ...
    async def get_routes(self, trip: Trip) -> list[Route]: ...


class SampleRoutes:
    source = "OFFLINE SAMPLE - synthetic estimates"

    async def get_routes(self, trip: Trip) -> list[Route]:
        return [Route(1920, 12000, 1500, "Sample A"), Route(1680, 13000, 1560, "Sample B")]


def directions(trip: Trip) -> str:
    params = {
        "api": "1",
        "origin": f"{trip.origin[0]},{trip.origin[1]}",
        "destination": f"{trip.destination[0]},{trip.destination[1]}",
        "travelmode": {"Car": "driving", "Two-wheeler": "two-wheeler"}[trip.mode],
    }
    return "https://www.google.com/maps/dir/?" + urlencode(params)


def describe(routes: list[Route], start: datetime) -> str:
    if not routes:
        return "No route returned for this trip."
    ranked = sorted(routes, key=lambda r: (r.seconds, r.meters))
    lines = []
    if len(ranked) == 1:
        lines.append("Only one route returned.")
    elif ranked[0].seconds == ranked[1].seconds:
        lines.append("Shortest ETAs tied. Shorter distance listed first.")
    elif ceil(ranked[0].seconds / 60) == ceil(ranked[1].seconds / 60):
        lines.append(
            "The top two estimates round to the same minute. The first is slightly quicker."
        )
    else:
        lines.append("Recommended first by lowest estimated travel time.")
    for i, route in enumerate(ranked, 1):
        arrival = (start.astimezone(UTC) + timedelta(seconds=route.seconds)).astimezone(
            start.tzinfo
        )
        name = route.description or f"Route {i}"
        label = " (default)" if "DEFAULT_ROUTE" in route.labels else ""
        if "DEFAULT_ROUTE_ALTERNATE" in route.labels:
            label = " (alternative)"
        eta = arrival.strftime("%H:%M" if arrival.date() == start.date() else "%a %H:%M")
        line = f"{i}. {name}{label}\n{ceil(route.seconds / 60)} min | {route.meters / 1000:.1f} km | arrive ~{eta}"
        if route.static_seconds is not None:
            line += f"\nWithout traffic: {ceil(route.static_seconds / 60)} min"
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
        self, identity: int, message_id: int, command: str, argument: str
    ) -> Reply | None:
        async with self.sessions.begin() as session:
            user = await session.scalar(
                select(Commuter).where(Commuter.telegram_id == identity).with_for_update()
            )
            if not user or user.step != "done" or not user.timezone:
                return Reply("Finish setup with /start or cancel an edit with /cancel.")
            if message_id <= user.last_message:
                return None
            user.last_message = message_id
            pref = await session.get(Preference, user.id)
            if not pref or pref.mode not in ("Car", "Two-wheeler"):
                return Reply("Traffic estimates currently support Car and Two-wheeler only.")
            now = datetime.now(ZoneInfo(user.timezone))
            departure = None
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
            trip = Trip(points[origin], points[dest], pref.mode, departure)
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
        heading = f"{origin.title()} to {dest} | {trip.mode}\nDepart {(departure or now):%H:%M %Z}"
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
        body = describe(routes, departure or now)
        if routes and trip.mode == "Two-wheeler":
            body += "\n\nTwo-wheeler routes are in beta. Sidewalks, pedestrian paths or bicycle paths may be missing."
        result = f"{heading}\n{self.provider.source}\n\n{body}"
        if len(result) > 1900:
            return Reply(
                "Route details are too long to display safely. Check Google Maps.", directions=link
            )
        return Reply(result + "\n\nMaps may recalculate directions.", directions=link)
