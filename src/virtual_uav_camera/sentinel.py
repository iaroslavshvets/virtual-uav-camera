"""Sentinel-2's pictures of a stretch of ground, as their public catalogue lists them: free,
taken every few days of the whole Earth at 10 metres a pixel, and published without a key."""
from __future__ import annotations

import json
import urllib.parse
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import cast

from .places import GroundBounds
from .web import Web

SEARCH_ADDRESS = "https://earth-search.aws.element84.com/v1/search"
# Pictures corrected for the atmosphere, so their colour is the ground's own.
COLLECTION = "sentinel-2-l2a"
PICTURES_A_PAGE = 100
TRUE_COLOUR_ASSET = "visual"
CLASSIFICATION_ASSET = "scl"
NEXT_PAGE = "next"


@dataclass(frozen=True)
class SentinelPicture:
    """One picture: when it was taken, how high the sun stood, and where its true colour
    and the classification of its pixels are published."""

    name: str
    taken: datetime
    sun_elevation_deg: float
    true_colour_address: str
    classification_address: str


class Sentinel2:
    def __init__(self, web: Web) -> None:
        self._web = web

    def pictures_of(self, ground: GroundBounds, first_day: date,
                    last_day: date) -> list[SentinelPicture]:
        """Every picture that touches the ground and was taken from the first day to the
        last, both whole."""
        address: str | None = f"{SEARCH_ADDRESS}?" + urllib.parse.urlencode({
            "collections": COLLECTION,
            "bbox": f"{ground.west_deg},{ground.south_deg},{ground.east_deg},{ground.north_deg}",
            "datetime": f"{_moment(first_day, time.min)}/{_moment(last_day, time.max)}",
            "limit": PICTURES_A_PAGE,
        })
        pictures: list[SentinelPicture] = []
        while address is not None:
            page = cast(dict[str, object], json.loads(self._web.fetched(address)))
            pictures.extend(
                _picture(listed)
                for listed in cast(list[dict[str, object]], page.get("features", [])))
            address = next(
                (cast(str, link["href"])
                 for link in cast(list[dict[str, object]], page.get("links", []))
                 if link.get("rel") == NEXT_PAGE), None)
        return pictures


def _moment(day: date, at: time) -> str:
    return datetime.combine(day, at.replace(microsecond=0), UTC).isoformat()


def _picture(listed: dict[str, object]) -> SentinelPicture:
    try:
        told = cast(dict[str, object], listed["properties"])
        assets = cast(dict[str, dict[str, object]], listed["assets"])
        return SentinelPicture(
            name=str(listed["id"]),
            taken=datetime.fromisoformat(str(told["datetime"])),
            sun_elevation_deg=float(cast(float, told["view:sun_elevation"])),
            true_colour_address=str(assets[TRUE_COLOUR_ASSET]["href"]),
            classification_address=str(assets[CLASSIFICATION_ASSET]["href"]))
    except (KeyError, TypeError, ValueError) as unreadable:
        raise LookupError(
            f"the catalogue lists a picture it does not describe: {unreadable}") from unreadable
