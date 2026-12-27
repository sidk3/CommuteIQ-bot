import logging
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field, TypeAdapter


class Place(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)


class Geocoder(Protocol):
    async def resolve(self, address: str) -> Place | None: ...


class LocalGeocoder:
    """Only exact, unambiguous entries are eligible."""

    def __init__(self, path: Path):
        self.entries: dict[str, Place] = {}
        try:
            if not path.is_file():
                return
            for item in TypeAdapter(list[Place]).validate_json(path.read_bytes()):
                key = item.name.strip().casefold()
                if not key or key in self.entries:
                    raise ValueError("Address book contains an empty or duplicate name")
                self.entries[key] = item
        except (OSError, ValueError):
            self.entries.clear()
            logging.getLogger(__name__).warning('{"event":"address_book_unavailable"}')

    async def resolve(self, address: str) -> Place | None:
        return self.entries.get(address.strip().casefold())


async def locate(text: str, pin: tuple[float, float] | None, geocoder: Geocoder) -> Place:
    if pin is not None:
        return Place(name="Shared pin", latitude=pin[0], longitude=pin[1])
    if text and len(text) <= 160:
        if text.count(",") == 1:
            pair = text.strip()
            if pair.startswith("(") and pair.endswith(")"):
                pair = pair[1:-1]
            lat, lon = pair.split(",")
            try:
                latitude, longitude = float(lat), float(lon)
            except ValueError:
                pass  # An address can contain a comma.
            else:
                return Place(name="Coordinates", latitude=latitude, longitude=longitude)
        entry = await geocoder.resolve(text)
        if entry:
            return entry
    raise ValueError("Location unavailable")
