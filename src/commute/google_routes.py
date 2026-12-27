import logging
import re
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from commute.config import ROUTES
from commute.routing import Point, Route, Trip, Unavailable
from commute.usage import Gateway

logger = logging.getLogger(__name__)
URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
MASK = "routes.duration,routes.staticDuration,routes.distanceMeters,routes.description,routes.routeLabels,routes.warnings"


def seconds(value: str) -> float:
    if not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,9})?s", value):
        raise ValueError
    return float(value[:-1])


class GoogleRoute(BaseModel):
    duration: str
    distanceMeters: int = Field(gt=0, strict=True)
    staticDuration: str | None = None
    description: str = ""
    routeLabels: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def normalize(self) -> Route:
        duration = seconds(self.duration)
        if duration <= 0:
            raise ValueError
        return Route(
            duration,
            self.distanceMeters,
            seconds(self.staticDuration) if self.staticDuration else None,
            self.description,
            self.routeLabels,
            self.warnings,
        )


class Response(BaseModel):
    routes: list[GoogleRoute] = Field(default_factory=list)


def waypoint(point: Point) -> dict[str, object]:
    return {"location": {"latLng": {"latitude": point[0], "longitude": point[1]}}}


class GoogleRoutes:
    source = "Google Maps | Traffic-aware estimates"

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
            return await self.gateway.call(ROUTES, send)
        except (httpx.HTTPError, TimeoutError, ValueError, SQLAlchemyError) as exc:
            logger.warning('{"event":"routes_unavailable","type":"%s"}', type(exc).__name__)
            raise Unavailable("Google Maps estimates unavailable. Try later.") from None
