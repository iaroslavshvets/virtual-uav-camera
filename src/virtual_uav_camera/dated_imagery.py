"""Dated imagery: the past releases of Esri World Imagery. Each release holds a picture of the
whole world, most of it the same picture as the release before, sometimes drawn anew; its
metadata says when the picture of a place was taken. Unless told otherwise, a world draws the
newest picture of its ground that was taken on another day than the current release's: maps
built for navigation are built from the current picture, and a camera that shows the very
picture a map holds is matched far more easily than a real one."""
from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import cast

from .map_tiles import MapTile
from .settings import CURRENT_RELEASE, ESRI_WAYBACK, OLDER_THAN_CURRENT_RELEASE, EsriWayback
from .web import Web
from .world_folder import IMAGERY_ZOOM

RELEASES_ADDRESS = (
    "https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json")
_PUBLISHED = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
# Which map tiles of a block a release holds: a release publishes a place no finer than the
# picture it holds of it was taken.
TILES_HELD_ADDRESS = (
    "https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tilemap/"
    "{release}/{level}/{row}/{col}/{across}/{down}")
# A release's metadata has one layer for each zoom, the finest zoom's first.
METADATA_LAYER_OF_ZOOM_ZERO = 23
TAKEN_FIELD = "SRC_DATE2"
CREDIT = "Esri, Vantor, Earthstar Geographics, and the GIS User Community"
MILLISECONDS_PER_SECOND = 1000.0


class NoOtherPicture(LookupError):
    """The ground has only ever had the picture the current release holds."""


#: A latitude and a longitude, in degrees.
Place = tuple[float, float]


@dataclass(frozen=True)
class Release:
    number: int
    published: date
    tile_address: str
    metadata_address: str

    def address_of(self, tile: MapTile) -> str:
        return (self.tile_address.replace("{level}", str(tile.zoom))
                .replace("{row}", str(tile.y)).replace("{col}", str(tile.x)))

    def address_of_what_holds(self, latitude_deg: float, longitude_deg: float) -> str:
        """Where the release says which picture it holds of a place, at the imagery's zoom."""
        asked = urllib.parse.urlencode({
            "f": "json", "where": "1=1", "geometry": f"{longitude_deg},{latitude_deg}",
            "geometryType": "esriGeometryPoint", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "outFields": TAKEN_FIELD,
            "returnGeometry": "false"})
        return (f"{self.metadata_address}/{METADATA_LAYER_OF_ZOOM_ZERO - IMAGERY_ZOOM}"
                f"/query?{asked}")


class DatedImagery:
    def __init__(self, web: Web) -> None:
        self._web = web
        self._releases: list[Release] | None = None
        self._pictures: dict[tuple[int, MapTile], bytes] = {}
        self._taken: dict[tuple[int, Place], date | None] = {}

    def releases(self) -> list[Release]:
        """Every release, from the oldest to the current one."""
        if self._releases is None:
            listed = cast(dict[str, dict[str, str]], json.loads(
                self._web.fetched(RELEASES_ADDRESS)))
            releases: list[Release] = []
            for number, entry in listed.items():
                published = _PUBLISHED.search(entry["itemTitle"])
                if published is None:
                    raise ValueError(f"release {number} does not say when it was published")
                year, month, day = (int(part) for part in published.groups())
                releases.append(Release(int(number), date(year, month, day), entry["itemURL"],
                                        entry["metadataLayerUrl"]))
            if not releases:
                raise ValueError("the release list is empty")
            self._releases = sorted(
                releases, key=lambda release: (release.published, release.number))
        return self._releases

    def release(self, number: int) -> Release:
        for release in self.releases():
            if release.number == number:
                return release
        raise ValueError(f"there is no release {number}")

    def picture(self, release: Release, tile: MapTile) -> bytes:
        """The release's picture of one map tile, as the web serves it."""
        key = (release.number, tile)
        if key not in self._pictures:
            self._pictures[key] = self._web.fetched(release.address_of(tile))
        return self._pictures[key]

    def holds_every_tile_of(self, release: Release, north_west: MapTile,
                            side_tiles: int) -> bool:
        """Whether the release holds a picture of every map tile of the block ``side_tiles``
        by ``side_tiles`` that has ``north_west`` at its corner."""
        held = cast(dict[str, list[int]], json.loads(self._web.fetched(
            TILES_HELD_ADDRESS.format(
                release=release.number, level=north_west.zoom, row=north_west.y,
                col=north_west.x, across=side_tiles, down=side_tiles))))
        return bool(held.get("data")) and all(held["data"])

    def taken(self, release: Release, latitude_deg: float, longitude_deg: float) -> date | None:
        """The day the release's picture of a place was taken; None where it does not say."""
        key = (release.number, (latitude_deg, longitude_deg))
        if key not in self._taken:
            answer = cast(dict[str, list[dict[str, dict[str, float | None]]]], json.loads(
                self._web.fetched(release.address_of_what_holds(latitude_deg, longitude_deg))))
            features = answer.get("features") or []
            stamp_ms = features[0]["attributes"].get(TAKEN_FIELD) if features else None
            self._taken[key] = None if stamp_ms is None else datetime.fromtimestamp(
                stamp_ms / MILLISECONDS_PER_SECOND, UTC).date()
        return self._taken[key]

    def newest_release_with_another_picture_of(self, places: Sequence[Place]) -> Release:
        """The newest release whose picture was taken on another day than the current
        release's at every one of ``places`` that has ever had another picture. Releases are
        told apart by when their picture was taken, not by the tiles they serve: a release
        often draws the same picture anew. A place's picture changes from one release to a
        later one and stays, so each place is searched by halves."""
        releases = self.releases()
        current = releases[-1]
        newest_differing: list[int] = []
        for place in places:
            now_taken = self.taken(current, *place)

            def differs(index: int, place: Place = place,
                        now_taken: date | None = now_taken) -> bool:
                then_taken = self.taken(releases[index], *place)
                return then_taken is not None and then_taken != now_taken

            if now_taken is None or len(releases) < 2 or not differs(0):
                continue
            differing, same = 0, len(releases) - 1
            while same - differing > 1:
                middle = (differing + same) // 2
                if differs(middle):
                    differing = middle
                else:
                    same = middle
            newest_differing.append(differing)
        if not newest_differing:
            raise NoOtherPicture(
                "no release holds a picture of this ground taken on another day than the "
                "current one's")
        return releases[min(newest_differing)]


class WaybackRelease:
    """The release of Esri World Imagery Wayback a world draws its ground from, as its
    settings choose it for the places along the ground."""

    provider = ESRI_WAYBACK

    def __init__(self, asked: EsriWayback, web: Web, places: Sequence[Place]) -> None:
        self._imagery = DatedImagery(web)
        self._places = places
        if asked.release == OLDER_THAN_CURRENT_RELEASE:
            self._release = self._imagery.newest_release_with_another_picture_of(places)
        elif asked.release == CURRENT_RELEASE:
            self._release = self._imagery.releases()[-1]
        else:
            self._release = self._imagery.release(asked.release)

    def picture(self, tile: MapTile) -> bytes:
        return self._imagery.picture(self._release, tile)

    def holds_every_tile_of(self, north_west: MapTile, side_tiles: int) -> bool:
        return self._imagery.holds_every_tile_of(self._release, north_west, side_tiles)

    def described(self) -> str:
        return f"of the release published {self._release.published.isoformat()}"

    def record(self) -> dict[str, object]:
        return {
            "source": ESRI_WAYBACK,
            "credit": CREDIT,
            "release": self._release.number,
            "published": self._release.published.isoformat(),
            "taken": self._days_taken(self._release),
            "current_picture_taken": self._days_taken(self._imagery.releases()[-1]),
        }

    def _days_taken(self, release: Release) -> list[str]:
        """The days the release's pictures of the places were taken, each once, oldest
        first."""
        return sorted({
            taken.isoformat() for place in self._places
            if (taken := self._imagery.taken(release, *place)) is not None})
