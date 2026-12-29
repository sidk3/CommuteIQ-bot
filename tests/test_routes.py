import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_hex
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
import pytest
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup
from pydantic import SecretStr, ValidationError
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from commute.config import ROUTES, Limits, Settings
from commute.database import Attempt
from commute.google_routes import URL, GoogleRoute, GoogleRoutes
from commute.onboarding import Onboarding
from commute.places import LocalGeocoder
from commute.routing import (
    Route,
    RouteCommands,
    RouteStep,
    SampleRoutes,
    Trip,
    Unavailable,
    departure_today,
    describe,
    highlights,
)
from commute.telegram import dispatcher, keyboard, route_html, simulated_update
from commute.usage import Blocked, Gateway

TRIP = Trip((10, 20), (30, 40), "Two-wheeler")


def config() -> Settings:
    return Settings(
        db_name="commute_test",
        offline=False,
        google_routes_key=SecretStr("fixture"),
        routes_monthly_limit=200,
        limits={},
    )


class IsolatedGateway(Gateway):
    def __init__(self, engine: AsyncEngine):
        super().__init__(config(), engine)
        self.op = "test." + token_hex(8)

    async def reserve(
        self, operation: str, *, user_id: int | None = None, sku: str | None = None
    ) -> int:
        assert operation == ROUTES
        limit = self.settings.budget(operation)
        if limit is None:
            raise Blocked
        self.settings.limits[self.op] = limit
        return await super().reserve(self.op)


async def test_adapter(engine: AsyncEngine) -> None:
    gateway = IsolatedGateway(engine)

    def respond(req: httpx.Request) -> httpx.Response:
        assert req.method == "POST" and str(req.url) == URL
        assert req.headers["X-Goog-Api-Key"] == "fixture"
        assert "routes.duration" in req.headers["X-Goog-FieldMask"]
        assert "routes.legs.steps.distanceMeters" in req.headers["X-Goog-FieldMask"]
        assert (
            "routes.legs.steps.navigationInstruction.instructions"
            in req.headers["X-Goog-FieldMask"]
        )
        data = json.loads(req.content)
        assert data["languageCode"] == "en"
        assert data["origin"]["location"]["latLng"] == {"latitude": 10, "longitude": 20}
        assert data["destination"]["location"]["latLng"] == {"latitude": 30, "longitude": 40}
        assert data["computeAlternativeRoutes"] and data["routingPreference"] == "TRAFFIC_AWARE"
        if data["travelMode"] == "TWO_WHEELER":
            assert "departureTime" not in data
        else:
            assert data["travelMode"] == "DRIVE" and data["departureTime"].endswith("Z")
        return httpx.Response(
            200,
            json={
                "routes": [
                    {
                        "description": "First",
                        "routeLabels": ["DEFAULT_ROUTE"],
                        "distanceMeters": 12345,
                        "duration": "1200.5s",
                        "staticDuration": "900s",
                    },
                    {
                        "description": "Second",
                        "distanceMeters": 14000,
                        "duration": "960s",
                        "warnings": ["Caution"],
                        "routeLabels": ["DEFAULT_ROUTE_ALTERNATE"],
                    },
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        api = GoogleRoutes(gateway, client)
        routes = await api.get_routes(TRIP)
        assert routes[0].static_seconds == 900
        result = describe(routes, datetime(2026, 1, 1, 8, 0, tzinfo=UTC))
        assert result.index("Second") < result.index("First")
        for expected in ["Caution", "⭐ Via Second", "08:16", "21 min", "Traffic +5 min"]:
            assert expected in result
        await api.get_routes(
            Trip(TRIP.origin, TRIP.destination, "Car", datetime.now(UTC) + timedelta(hours=1))
        )
        with pytest.raises(Unavailable):
            await api.get_routes(
                Trip(TRIP.origin, TRIP.destination, "Car", datetime.now(UTC) - timedelta(hours=1))
            )
    async with engine.connect() as conn:
        assert list(
            await conn.scalars(select(Attempt.outcome).where(Attempt.operation == gateway.op))
        ) == ["success", "success"]


def test_rounded_eta_explanation() -> None:
    result = describe([Route(1015, 4800), Route(984, 5900)], datetime.now(UTC))
    assert "<1 min slower" in result
    assert result.index("5.9 km") < result.index("4.8 km")


def test_shared_landmarks_and_duplicate_summaries() -> None:
    def route(instruction: str) -> Route:
        return GoogleRoute.model_validate(
            {
                "duration": "985s",
                "staticDuration": "980s",
                "distanceMeters": 4800,
                "description": "Shared Rd",
                "legs": [
                    {
                        "steps": [
                            {
                                "navigationInstruction": {
                                    "instructions": "Pass by the Shared Bank (on the left)"
                                }
                            },
                            {"navigationInstruction": {"instructions": instruction}},
                            {},
                        ]
                    }
                ],
            }
        ).normalize()

    text = describe(
        [
            route("Turn left after Lake Hotel & Spa (on the right)"),
            route("Turn right onto Garden Rd/Shared Rd"),
        ],
        datetime.now(UTC),
    )
    assert "⭐ Near Lake Hotel & Spa" in text
    assert "2. Via Garden Rd" in text
    assert "Near Shared" not in text and "baseline" not in text
    assert "Turn left after Lake Hotel & Spa (on the right)" in text
    assert "Turn right onto Garden Rd/Shared Rd" in text
    html = route_html(text)
    assert html.count("<blockquote>") == html.count("</blockquote>") == 2
    assert "<b>⭐ Near Lake Hotel &amp; Spa</b>" in html
    assert "<b>17 min</b>" in html
    assert "&lt;script&gt;" in route_html("⭐ Near <script>")


def test_route_guide_distances_and_gaps() -> None:
    route = GoogleRoute.model_validate(
        {
            "duration": "985s",
            "distanceMeters": 4800,
            "legs": [
                {
                    "steps": [
                        {"distanceMeters": 200},
                        {
                            "distanceMeters": 1100,
                            "navigationInstruction": {
                                "instructions": "Turn left onto Park Rd\nPass by Lake Hotel (on the right)"
                            },
                        },
                        {"navigationInstruction": {"instructions": "Turn right onto East Bridge"}},
                        {
                            "distanceMeters": 300,
                            "navigationInstruction": {"instructions": "Turn left after West Mall"},
                        },
                    ]
                }
            ],
        }
    ).normalize()
    guide = highlights(route, [route], "Via Park Rd")
    assert guide == [
        "› 200 m · Turn left onto Park Rd",
        "› Pass by Lake Hotel (on the right)",
        "› 1.3 km · Turn right onto East Bridge",
        "› Turn left after West Mall",
    ]
    assert highlights(route, [route], "Via Park Rd", 0) == []


def test_guide_keeps_distinguishing_turn_in_order() -> None:
    common = [RouteStep(f"Turn right onto Road {i}", i * 200) for i in range(10)]
    key = RouteStep("Turn left at Lake Hotel & Spa", 920)
    route = Route(900, 2200, steps=(*common[:5], key, *common[5:], key))
    other = Route(920, 2300, steps=tuple(common))
    guide = highlights(route, [route, other], "Near Lake Hotel & Spa")
    assert len(guide) == 4
    assert sum("Hotel" in s for s in guide) == 1
    assert "Road 0" in guide[0] and "Road 9" in guide[-1]
    assert "Hotel &amp; Spa" in route_html("\n".join(guide))


def test_landmark_fallback() -> None:
    routes = [
        Route(1200, 5000, description="Lake Rd", landmarks=("Shared Mall",)),
        Route(1300, 5500, description="Lake Rd and East Hwy", landmarks=("Shared Mall",)),
    ]
    text = describe(routes, datetime.now(UTC))
    assert "Via Lake Rd" in text and "Via East Hwy" in text
    assert "Shared Mall" not in text


def test_early_turn_and_major_road_beat_unfamiliar_shop() -> None:
    shared = RouteStep("Continue on City Flyover", 0)
    route = Route(
        700,
        4200,
        description="Lake Rd and West Hwy",
        landmarks=("Corner Laundry",),
        steps=(
            shared,
            RouteStep("Turn left onto Market Rd", 500),
            RouteStep("Pass by Corner Laundry", None),
            RouteStep("Merge onto West Hwy", 2500),
        ),
    )
    other = Route(800, 4700, description="Lake Rd", steps=(shared,))
    summary = describe([route, other], datetime.now(UTC), detail_limit=2)
    assert "⭐ Via West Hwy" in summary and "Corner Laundry" not in summary
    assert summary.index("500 m · Turn left onto Market Rd") < summary.index("Merge onto West Hwy")


@pytest.mark.parametrize("code", [403, 429, 500, 200, 0])
async def test_failure_no_retry_or_leak(engine: AsyncEngine, code: int) -> None:
    gateway = IsolatedGateway(engine)
    calls = 0

    def fail(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if not code:
            raise httpx.ReadTimeout("sensitive data")
        return httpx.Response(
            code, json={"routes": [{"duration": "sensitive data", "distanceMeters": 1}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as client:
        with pytest.raises(Unavailable) as exc:
            await GoogleRoutes(gateway, client).get_routes(TRIP)
        assert "sensitive" not in str(exc.value) and calls == 1
    async with engine.connect() as conn:
        assert (
            await conn.scalar(select(Attempt.outcome).where(Attempt.operation == gateway.op))
            == "failed"
        )


async def test_cap(engine: AsyncEngine) -> None:
    gateway = IsolatedGateway(engine)
    gateway.settings.routes_monthly_limit = 10
    gateway.settings.limits[ROUTES] = Limits(minute=500, day=500, month=500)
    with pytest.raises(ValidationError):
        Settings(routes_monthly_limit=401)
    async with engine.begin() as conn:
        await conn.execute(
            insert(Attempt),
            [
                {
                    "operation": gateway.op,
                    "outcome": "failed",
                    "started": datetime.now(UTC).replace(
                        day=1, hour=0, minute=0, second=0, microsecond=0
                    ),
                }
                for _ in range(9)
            ],
        )
    send = AsyncMock()
    try:
        await gateway.call(ROUTES, send)
        with pytest.raises(Blocked):
            await gateway.call(ROUTES, send)
        send.assert_awaited_once()
    finally:
        async with engine.begin() as conn:
            await conn.execute(delete(Attempt).where(Attempt.operation == gateway.op))


async def test_no_key_or_offline(engine: AsyncEngine) -> None:
    settings = config()
    send = AsyncMock()
    gateway = Gateway(settings, engine)
    settings.offline = True
    with pytest.raises(Blocked):
        await gateway.call(ROUTES, send)
    settings.offline = False
    settings.google_routes_key = SecretStr("")
    with pytest.raises(Blocked):
        await gateway.call(ROUTES, send)
    send.assert_not_awaited()


def test_empty_tie_single_dst() -> None:
    start = datetime(2026, 3, 8, 1, 30, tzinfo=ZoneInfo("America/New_York"))
    with pytest.raises(ValueError):
        departure_today(start, "02:30")
    assert "No route" in describe([], start)
    assert "03:30" in describe([Route(3600, 100)], start)
    assert "⭐ Route 1" in describe([Route(10, 1)], start)
    assert "tied" in describe([Route(10, 2), Route(10, 1)], start)


async def test_bot_routes(uid: int, engine: AsyncEngine) -> None:
    flow = Onboarding(engine, LocalGeocoder(Path("data/demo_addresses.json")))
    for seq, msg in enumerate(
        [
            "/start",
            "10,20",
            "Yes",
            "30,40",
            "Yes",
            "08:40",
            "18:00",
            "Two-wheeler",
            "Weekdays",
            "Skip",
            "Asia/Kolkata",
        ],
        1,
    ):
        await flow.receive(uid, seq, msg)
    sample = SampleRoutes()
    dp = dispatcher(flow, RouteCommands(engine, sample))
    async with Bot("1:" + token_hex(16)) as bot:
        first = await dp.feed_update(bot, simulated_update(uid, 12, "/office"))
        assert "OFFLINE SAMPLE" in first.text and "beta" in first.text
        assert "distances from start" in first.text
        assert route_html(first.text).count("<blockquote>") == 2
        assert isinstance(keyboard(first), InlineKeyboardMarkup)
        params = parse_qs(urlparse(first.directions).query)
        assert params["origin"] == ["10.0,20.0"] and params["travelmode"] == ["two-wheeler"]
        repeat = await dp.feed_update(bot, simulated_update(uid, 12, "/office"))
        assert repeat is None
        restart = RouteCommands(engine, sample)
        again = await restart.receive(uid, 13, "/office", "")
        assert again and "wait" in again.text
        other = await restart.receive(uid + 1, 1, "/home", "")
        assert other and not other.directions
        reverse = await dp.feed_update(bot, simulated_update(uid, 14, "/home"))
        assert parse_qs(urlparse(reverse.directions).query)["origin"] == ["30.0,40.0"]
    missing = await RouteCommands(engine, None).receive(uid, 15, "/home", "")
    assert missing and missing.directions and "not configured" in missing.text
    with patch("commute.routing.datetime", wraps=datetime) as clock:
        clock.now.return_value = datetime(2026, 1, 5, 7, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        today = await RouteCommands(engine, None).receive(uid, 16, "/today", "")
        assert today and today.directions and "10.0%2C20.0" in today.directions
        clock.now.return_value = datetime(2026, 1, 4, 7, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        weekend = await restart.receive(uid, 17, "/today", "")
        assert weekend and "No usual commute" in weekend.text
