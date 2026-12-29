import logging
import re
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy.exc import SQLAlchemyError

from commute.config import ROUTES
from commute.routing import Point, Route, RouteStep, Trip, Unavailable
from commute.usage import Gateway

logger = logging.getLogger(__name__)
URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
MASK = (
    "routes.duration,routes.staticDuration,routes.distanceMeters,routes.description,"
    "routes.routeLabels,routes.warnings,routes.legs.steps.navigationInstruction.instructions,"
    "routes.legs.steps.distanceMeters,routes.polyline.geoJsonLinestring"
)


class Instruction(BaseModel):
    instructions: str = ""


class Step(BaseModel):
    navigationInstruction: Instruction | None = None
    distanceMeters: int | None = Field(default=None, ge=0)


class Leg(BaseModel):
    steps: list[Step] = Field(default_factory=list)


def route_steps(legs: list[Leg]) -> tuple[RouteStep, ...]:
    steps = []
    offset: int | None = 0
    for leg in legs:
        for step in leg.steps:
            if step.navigationInstruction:
                for i, line in enumerate(step.navigationInstruction.instructions.splitlines()):
                    line = " ".join(line.split())
                    if line:
                        # Pass-by cues occur somewhere along the segment, not at its start.
                        at_start = i == 0 and not line.lower().startswith("pass by")
                        steps.append(RouteStep(line, offset if at_start else None))
            if offset is not None and step.distanceMeters is not None:
                offset += step.distanceMeters
            else:
                offset = None
    return tuple(steps)


def cues(legs: list[Leg]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Use explicit English wayfinding cues only. Never infer a nearby business."""
    places: dict[str, None] = {}
    roads: dict[str, None] = {}
    for leg in legs:
        for step in leg.steps:
            if not step.navigationInstruction:
                continue
            for line in step.navigationInstruction.instructions.splitlines():
                landmark = re.search(
                    r"^(?:pass by|turn (?:left|right) (?:at|after)|at) (?:the )?(.+?)(?= \(| onto | toward |,|$)",
                    line.strip(),
                    re.I,
                )
                if landmark:
                    name = landmark[1].strip(" .")
                    if (
                        3 <= len(name) <= 42
                        and (name[0].isupper() or name[0].isdigit())
                        and name.casefold()
                        not in {"roundabout", "junction", "traffic light", "intersection", "fork"}
                    ):
                        places[name] = None
                road = re.search(r"\b(?:onto|continue (?:on|to)) (.+?)(?= \(|,|$)", line, re.I)
                if road:
                    for part in road[1].split("/"):
                        name = part.strip(" .")
                        if 3 <= len(name) <= 42 and name.casefold() != "unnamed road":
                            roads[name] = None
    return tuple(places), tuple(roads)


def seconds(value: str) -> float:
    if not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,9})?s", value):
        raise ValueError
    return float(value[:-1])


class Polyline(BaseModel):
    geoJsonLinestring: dict[str, object] = Field(default_factory=dict)

    def path(self) -> tuple[Point, ...]:
        try:
            raw = self.geoJsonLinestring.get("coordinates")
            points = TypeAdapter(list[Point]).validate_python(raw)
            if len(points) >= 2 and all(-180 <= x <= 180 and -90 <= y <= 90 for x, y in points):
                return tuple((lat, lon) for lon, lat in points)
        except ValueError:
            pass
        return ()


class GoogleRoute(BaseModel):
    duration: str
    distanceMeters: int = Field(gt=0, strict=True)
    staticDuration: str | None = None
    description: str = ""
    routeLabels: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    legs: list[Leg] = Field(default_factory=list)
    polyline: Polyline = Field(default_factory=Polyline)

    def normalize(self) -> Route:
        duration = seconds(self.duration)
        if duration <= 0:
            raise ValueError
        return Route(
            duration,
            self.distanceMeters,
            seconds(self.staticDuration) if self.staticDuration else None,
            re.sub(r" (?:আৰু|और|మరియు) ", " and ", self.description),
            self.routeLabels,
            self.warnings,
            *cues(self.legs),
            steps=route_steps(self.legs),
            path=self.polyline.path(),
        )


class Response(BaseModel):
    routes: list[GoogleRoute] = Field(default_factory=list)


def waypoint(point: Point) -> dict[str, object]:
    return {"location": {"latLng": {"latitude": point[0], "longitude": point[1]}}}


class GoogleRoutes:
    source = "Google Maps · Traffic estimates"

    def __init__(self, gateway: Gateway, client: httpx.AsyncClient):
        self.gateway = gateway
        self.client = client

    async def get_routes(self, trip: Trip) -> list[Route]:
        mode = {"Two-wheeler": "TWO_WHEELER", "Car": "DRIVE"}.get(trip.mode)
        if not mode:
            raise Unavailable("Mode unavailable.")
        payload: dict[str, object] = {
            "origin": waypoint(trip.origin),
            "destination": waypoint(trip.destination),
            "travelMode": mode,
            "languageCode": "en",
            "routingPreference": "TRAFFIC_AWARE",
            "computeAlternativeRoutes": True,
            "polylineEncoding": "GEO_JSON_LINESTRING",
        }
        if trip.departure is not None:
            if trip.departure.utcoffset() is None or trip.departure <= datetime.now(UTC):
                raise Unavailable("Choose a future departure time.")
            payload["departureTime"] = (
                trip.departure.astimezone(UTC).isoformat().replace("+00:00", "Z")
            )

        async def send() -> list[Route]:
            response = await self.client.post(
                URL,
                json=payload,
                headers={
                    "X-Goog-Api-Key": self.gateway.settings.google_routes_key.get_secret_value().strip(),
                    "X-Goog-FieldMask": MASK,
                },
                timeout=8,
                follow_redirects=False,
            )
            if response.is_error:
                logger.warning('{"event":"routes_http_error","status":%d}', response.status_code)
            if response.status_code in (401, 403):
                raise Unavailable("Google Maps denied access. Check Routes API configuration.")
            if response.status_code == 429:
                raise Unavailable("Google Maps request limit reached. Try later.")
            response.raise_for_status()
            return [
                route.normalize() for route in Response.model_validate_json(response.content).routes
            ]

        try:
            sku = "enterprise" if mode == "TWO_WHEELER" else "pro"
            return await self.gateway.call(ROUTES, send, user_id=trip.user_id, sku=sku)
        except (httpx.HTTPError, TimeoutError, ValueError, SQLAlchemyError) as exc:
            logger.warning('{"event":"routes_unavailable","type":"%s"}', type(exc).__name__)
            raise Unavailable("Google Maps estimates unavailable. Try later.") from None
