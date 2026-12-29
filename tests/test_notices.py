import json
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import pytest
from aiogram.types import InlineKeyboardMarkup
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from commute.briefings import Briefings
from commute.database import Commuter, Preference
from commute.geometry import distance, via
from commute.google_routes import GoogleRoute
from commute.notices import Calendar, Event, LocalEvents, calendar
from commute.onboarding import Onboarding, Reply
from commute.places import LocalGeocoder
from commute.routing import Route, RouteCommands, Trip, map_links, rank, route_names
from commute.telegram import keyboard

IST = ZoneInfo("Asia/Kolkata")
START = datetime(2027, 1, 1, 8, 10, tzinfo=IST)
PATH = ((17.0, 78.0), (17.0, 78.01), (17.0, 78.02))
ALT = (PATH[0], (17.01, 78.01), PATH[-1])
TRIP = Trip(PATH[0], PATH[-1], "Two-wheeler")


def test_calendar_rules_and_source_dates(tmp_path: Path) -> None:
    holidays = calendar()
    assert holidays.covered(START.date())
    assert not holidays.covered(date(2032, 1, 1))
    assert not holidays.get_holidays(START.date())[0].skips("telangana")
    bhogi = holidays.get_holidays(date(2027, 1, 14))[0]
    assert bhogi.skips("telangana") and not bhogi.skips("national")
    national = holidays.get_holidays(date(2027, 1, 26))[0]
    assert national.skips("national") and not national.skips("notify")
    assert len(holidays.get_holidays(date(2027, 8, 15))) == 3
    (tmp_path / "holiday_overrides.json").write_text(
        json.dumps(
            {
                "2027-01-26": [],
                "2027-01-28": [
                    dict(
                        name="Sample day",
                        kind="school",
                        verified="2026-12-20",
                        source="Example",
                        url="https://example.org/",
                    )
                ],
            }
        )
    )
    overrides = Calendar(tmp_path)
    assert overrides.get_holidays(date(2027, 1, 26)) == ()
    assert not overrides.get_holidays(date(2027, 1, 28))[0].skips("telangana")
    assert overrides.get_holidays(date(2027, 8, 15))[0].skips("national")


def fixture_event(**kwargs: object) -> Event:
    fields = dict(
        point=[17, 78.005],
        name="Sample works",
        category="construction",
        location="Example Bridge",
        source="Sample advisory",
        url="https://example.org/advisory",
        radius_m=200,
        start=START + timedelta(minutes=36),
        end=START + timedelta(hours=1),
        verified=START - timedelta(hours=5),
        reliability="authority",
        confidence="high",
        restriction="Eastbound closure",
        closure=True,
    )
    return Event.model_validate(fields | kwargs)


def test_relevance_time_location_freshness(tmp_path: Path) -> None:
    e = fixture_event()
    assert distance(e.point, PATH) < 1 and distance(e.point, ALT) > 300
    assert not e.relevant(ALT, START, 3600)
    assert not e.relevant(PATH, START, 36 * 60)
    assert e.relevant(PATH, START, 36 * 60 + 1)
    assert not e.relevant(PATH, e.end, 600)
    assert not e.relevant((), START, 3600)
    assert not fixture_event(confidence="low").relevant(PATH, START, 3600)
    with pytest.raises(ValidationError):
        fixture_event(verified="2026-12-30T08:00")
    with pytest.raises(ValidationError):
        fixture_event(point=[91, 78])
    with pytest.raises(ValidationError):
        fixture_event(reliability="venue")
    path = tmp_path / "events.json"
    path.write_text("[" + fixture_event(verified=START - timedelta(days=3)).model_dump_json() + "]")
    assert not LocalEvents(path).get_events(START)
    path.write_text("not valid")
    assert not LocalEvents(path).get_events(START)
    assert len(LocalEvents().get_events(START)) == 3
    assert not LocalEvents().get_events(START + timedelta(days=32))


def test_geojson_and_maps_order() -> None:
    def route(line: object) -> Route:
        return GoogleRoute.model_validate(
            dict(
                duration="600s",
                distanceMeters=2100,
                description="Park Rd আৰু West Hwy",
                polyline={"geoJsonLinestring": {"coordinates": line}},
            )
        ).normalize()

    short = route([[78, 17], [78.01, 17], [78.02, 17]])
    assert short.path == PATH and short.description == "Park Rd and West Hwy"
    assert not route([[200, 20], [20, 30]]).path
    assert not route([None]).path
    longer = Route(600, 3000, description="East Flyover", landmarks=("Tiny Laundry",), path=ALT)
    ranked = rank([longer, short])
    assert route_names(ranked) == ["Via West Hwy", "Via East Flyover"]
    links = map_links(TRIP, ranked)
    assert len(set(u for _, u in links)) == 2
    assert "West Hwy" in links[0][0] and "East Flyover" in links[1][0]
    for i, (_, url) in enumerate(links):
        q = parse_qs(urlparse(url).query)
        assert q["travelmode"] == ["two-wheeler"]
        assert q["waypoints"] == [("17.000000,78.010000", "17.010000,78.010000")[i]]
    assert not via(PATH, [PATH]) and not via((), [PATH])
    assert "waypoints" not in map_links(TRIP, [short])[0][1]
    shared = ((17.0, 78.0), (17.0, 78.01), (17.0, 78.02), (17.0, 78.03), (17.0, 78.04))
    assert via(
        shared,
        [(shared[0], (17.01, 78.01), *shared[2:]), (*shared[:3], (17.01, 78.03), shared[-1])],
    ) == (shared[1], shared[3])


class Provider:
    source = "Synthetic routes"
    calls = 0

    async def get_routes(self, trip: Trip) -> list[Route]:
        self.calls += 1
        return [
            Route(600, 2400, description="Short Rd", path=PATH),
            Route(720, 2600, description="Clear Hwy", path=ALT),
        ]


class Events:
    def get_events(self, now: datetime) -> tuple[Event, ...]:
        return (fixture_event(),)


async def test_policy_and_scheduled_closure(engine: AsyncEngine, uid: int) -> None:
    flow = Onboarding(engine, LocalGeocoder(Path("none")))
    for i, msg in enumerate(
        [
            "/start",
            "17,78",
            "yes",
            "17,78.02",
            "yes",
            "08:40",
            "18:00",
            "Car",
            "Every day",
            "Skip",
            "Asia/Kolkata",
        ],
        1,
    ):
        await flow.receive(uid, i, msg)
    provider = Provider()
    routes = RouteCommands(engine, provider, 0, local_events=Events())
    sent = []

    async def send(identity: int, reply: Reply) -> None:
        assert identity == uid
        sent.append(reply)

    now = START
    service = Briefings(engine, routes, send, lambda: now)
    with patch("commute.routing.datetime", wraps=datetime) as clock:
        clock.now.return_value = START
        policy = await routes.receive(uid, 12, "/holidays", "telangana")
        assert policy and "Bhogi (general) · skip" in policy.text
        await service.tick()
        assert len(sent) == 1 and provider.calls == 1
        result = sent[0]
        assert "New Year's Day (optional)" in result.text
        assert result.text.index("Clear Hwy") < result.text.index("Short Rd")
        assert "Eastbound closure" in result.text
        markup = keyboard(result)
        assert isinstance(markup, InlineKeyboardMarkup)
        rows = markup.inline_keyboard
        assert "Clear Hwy" in rows[0][0].text and rows[0][0].url != rows[1][0].url
        assert any(row[0].url == "https://example.org/advisory" for row in rows)
        now = START.replace(day=14)
        clock.now.return_value = now
        await service.tick()
        assert len(sent) == 1 and provider.calls == 1
        today = await routes.receive(uid, 13, "/today", "")
        assert today and "Briefings skipped" in today.text and provider.calls == 1
        manual = await routes.receive(uid, 14, "/home", "")
        assert manual and manual.map_links and "Bhogi" in manual.text
        await routes.receive(uid, 15, "/holidays", "notify")
        await service.tick()
        assert len(sent) == 2 and provider.calls == 3
    async with engine.connect() as conn:
        assert (
            await conn.scalar(
                select(Preference.holiday_policy).join(Commuter).where(Commuter.telegram_id == uid)
            )
            == "notify"
        )
    assert not routes.skipped(date(2027, 1, 26), "America/Chicago", "national")
