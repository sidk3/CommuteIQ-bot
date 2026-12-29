"""Versioned local calendars and transient relevance checks for city trips."""

import json
import logging
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Literal, Protocol, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    TypeAdapter,
    model_validator,
)

from commute.geometry import Point, distance

ROOT = Path(__file__).parent
POLICIES = {
    "national": "Skip national holidays",
    "telangana": "Skip national + Telangana general holidays",
    "notify": "Keep all scheduled briefings",
}
NATIONAL = {"01-26": "Republic Day", "08-15": "Independence Day", "10-02": "Gandhi Jayanti"}
INDIA = {"Asia/Kolkata", "Asia/Calcutta"}


class Notice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=70)
    source: str = Field(min_length=1, max_length=60)
    url: HttpUrl


class Holiday(Notice):
    day: date
    kind: Literal["national", "general", "optional", "school", "organisation"]
    verified: date

    def skips(self, policy: str) -> bool:
        if self.kind == "national":
            return policy in {"national", "telangana"}
        return self.kind in {"general", "organisation"} and policy == "telangana"


class HolidayProvider(Protocol):
    def get_holidays(self, day: date) -> tuple[Holiday, ...]: ...
    def covered(self, day: date) -> bool: ...


class Calendar:
    def __init__(self, root: Path = ROOT):
        self.years: set[int] = set()
        self.entries: dict[date, tuple[Holiday, ...]] = {}
        try:
            for group in json.loads((root / "holidays.json").read_text(encoding="utf-8")):
                year = int(group["year"])
                items = []
                for kind in ("general", "optional"):
                    for key, name in group[kind].items():
                        items.append(
                            Holiday.model_validate(
                                dict(
                                    day=f"{year}-{key}",
                                    kind=kind,
                                    name=name,
                                    source=group["source"],
                                    url=group["url"],
                                    verified=group["verified"],
                                )
                            )
                        )
                for h in items:
                    self.entries[h.day] = (*self.entries.get(h.day, ()), h)
                self.years.add(year)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            logging.warning("Regional holiday coverage incomplete")
        self.overrides: dict[date, tuple[Holiday, ...]] = {}
        try:
            changes = json.loads((root / "holiday_overrides.json").read_text(encoding="utf-8"))
            self.overrides = {
                date.fromisoformat(day): tuple(
                    Holiday(day=date.fromisoformat(day), **item) for item in rows
                )
                for day, rows in changes.items()
            }
        except (OSError, ValueError, TypeError, AttributeError):
            logging.warning("Holiday overrides unavailable")

    def covered(self, day: date) -> bool:
        return day.year in self.years or day in self.overrides

    def get_holidays(self, day: date) -> tuple[Holiday, ...]:
        if day in self.overrides:
            return self.overrides[day]
        rows = self.entries.get(day, ())
        if name := NATIONAL.get(day.strftime("%m-%d")):
            return (
                Holiday(
                    day=day,
                    name=name,
                    kind="national",
                    source="Gazette of India",
                    url=HttpUrl("https://www.mha.gov.in/files/notice_document/video_67.PDF#page=3"),
                    verified=date(2026, 12, 29),
                ),
                *rows,
            )
        return rows


class Event(Notice):
    category: str = Field(min_length=1, max_length=50)
    location: str = Field(min_length=1, max_length=60)
    point: Point
    radius_m: int = Field(gt=0, le=3000)
    start: AwareDatetime
    end: AwareDatetime
    dates_only: bool = False
    verified: AwareDatetime
    reliability: Literal["authority", "venue", "organizer", "unverified"]
    confidence: Literal["high", "medium", "low"]
    restriction: str = Field(default="", max_length=90)
    closure: bool = False

    @model_validator(mode="after")
    def normalize(self) -> Self:
        if self.start >= self.end or not (
            -90 <= self.point[0] <= 90 and -180 <= self.point[1] <= 180
        ):
            raise ValueError("Invalid time or location")
        if self.closure and (
            not self.restriction or self.reliability != "authority" or self.dates_only
        ):
            raise ValueError("A closure needs a timed authority notice")
        return self

    def relevant(self, path: tuple[Point, ...], start: datetime, seconds: float) -> bool:
        departure = start.astimezone(UTC)
        return (
            len(path) > 1
            and self.start < departure + timedelta(seconds=seconds)
            and self.end > departure
            and self.reliability != "unverified"
            and self.confidence != "low"
            and distance(self.point, path) <= self.radius_m
        )

    def blocks(self, path: tuple[Point, ...]) -> bool:
        return (
            self.closure
            and self.confidence == "high"
            and distance(self.point, path) <= min(25, self.radius_m)
        )

    def label(self) -> str:
        note = " · hours unconfirmed" if self.dates_only else ""
        if self.restriction:
            note += f" · {self.restriction}"
        return f"⚠ Near {self.location} · {self.name}{note}"


class EventProvider(Protocol):
    def get_events(self, now: datetime) -> tuple[Event, ...]: ...


class LocalEvents:
    def __init__(self, path: Path = ROOT / "events.json"):
        self.items: list[Event] = []
        try:
            self.items = TypeAdapter(list[Event]).validate_json(path.read_bytes())
        except (OSError, ValueError):
            logging.warning("Event coverage unavailable")

    def get_events(self, now: datetime) -> tuple[Event, ...]:
        return tuple(
            e
            for e in self.items
            if e.end > now
            and timedelta(0) <= now - e.verified <= timedelta(days=2 if e.restriction else 31)
        )


@cache
def calendar() -> Calendar:
    return Calendar()


@cache
def events() -> LocalEvents:
    return LocalEvents()
