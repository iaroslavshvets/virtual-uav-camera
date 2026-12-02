"""A pretend web for the tests: terrain tiles of one elevation everywhere, and
dated imagery releases whose map tiles say which picture and which tile they are, and whose
metadata says when that picture was taken. Every release draws its tiles anew, so no two
releases serve the same bytes even of the same picture. The releases hold map tiles down to
a sharpest zoom, the imagery's own unless a test asks for sharper.

It is also a tile server of a picture of its own, at ``TILE_SERVER`` with rows counted from
the north and at ``TILE_SERVER_COUNTING_FROM_THE_SOUTH`` with rows counted from the south, as
TMS counts them, down to the same sharpest zoom."""
from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import cast

import cv2
import numpy as np
import numpy.typing as npt

from virtual_uav_camera.dated_imagery import RELEASES_ADDRESS, TILES_HELD_ADDRESS
from virtual_uav_camera.map_tiles import MapTile
from virtual_uav_camera.terrain import TERRAIN_ADDRESS

MAP_TILE_SIDE_PX = 256
SEA_LEVEL_RED = 128
TERRAIN_M = 120
IMAGERY_ADDRESS = "https://imagery.test/release/{number}/{level}/{row}/{col}"
METADATA_ADDRESS = "https://metadata.test/release/{number}"
IMAGERY_ZOOM = 16
METADATA_LAYER_OF_THE_IMAGERY_ZOOM = 7
TILE_SERVER = "https://tiles.test/{z}/{x}/{y}.png"
TILE_SERVER_COUNTING_FROM_THE_SOUTH = "https://tms.test/{z}/{x}/{-y}.png"
#: The picture the tile server holds of every place.
TILE_SERVER_S_PICTURE = 5
#: When each picture was taken.
TAKEN: Mapping[int, date] = {1: date(2008, 5, 5), 2: date(2017, 5, 5), 3: date(2022, 2, 28)}
#: Release number to the day it was published and the picture it holds of every place.
RELEASES: Mapping[int, tuple[str, int]] = {
    10: ("2014-02-20", 1), 20: ("2017-05-31", 2), 30: ("2019-10-09", 2),
    40: ("2022-06-08", 3), 50: ("2024-03-28", 3)}
_TERRAIN_TILE = re.compile(re.escape(TERRAIN_ADDRESS) + r"/(\d+)/(\d+)/(\d+)\.png")
_MAP_TILE = re.compile(r"https://imagery\.test/release/(\d+)/(\d+)/(\d+)/(\d+)")
_SERVED_TILE = re.compile(r"https://(tiles|tms)\.test/(\d+)/(\d+)/(\d+)\.png")
_METADATA = re.compile(r"https://metadata\.test/release/(\d+)/(\d+)/query\?(.+)")
_TILES_HELD = re.compile(
    re.escape(TILES_HELD_ADDRESS).replace(r"\{", "{").replace(r"\}", "}").format(
        release=r"(\d+)", level=r"(\d+)", row=r"(\d+)", col=r"(\d+)", across=r"(\d+)",
        down=r"(\d+)"))

Picture = npt.NDArray[np.uint8]


def _png(picture: Picture) -> bytes:
    encoded, data = cv2.imencode(".png", picture)
    assert encoded
    return cast(npt.NDArray[np.uint8], data).tobytes()


def terrain_tile(red: int = SEA_LEVEL_RED, green: int = TERRAIN_M, blue: int = 0) -> bytes:
    picture: Picture = np.empty((MAP_TILE_SIDE_PX, MAP_TILE_SIDE_PX, 3), np.uint8)
    picture[:] = (blue, green, red)
    return _png(picture)


def picture_colour(picture: int, x: int, y: int) -> tuple[int, int, int]:
    """The colour, blue green red, the pretend imagery paints a whole map tile."""
    return (picture * 40, x % 256, y % 256)


def _painted(picture: int, column: int, row: int) -> Picture:
    painted: Picture = np.empty((MAP_TILE_SIDE_PX, MAP_TILE_SIDE_PX, 3), np.uint8)
    painted[:] = picture_colour(picture, column, row)
    return painted


class PretendWeb:
    """Answers every terrain tile, the release list, every release's map tiles and when the
    picture at a place was taken. The pictures the releases hold of one place can be set
    apart from the rest with ``hold_at``."""

    def __init__(self, sharpest_zoom: int = IMAGERY_ZOOM) -> None:
        self.asked: list[str] = []
        self._pictures_of: dict[tuple[int, int], Mapping[int, int]] = {}
        self._sharpest_zoom = sharpest_zoom

    def hold_at(self, latitude_deg: float, longitude_deg: float,
                picture_of_release: Mapping[int, int]) -> None:
        tile = MapTile.holding(latitude_deg, longitude_deg, IMAGERY_ZOOM)
        self._pictures_of[(tile.x, tile.y)] = picture_of_release

    def _picture(self, number: int, column: int, row: int) -> int:
        return self._pictures_of.get((column, row), {}).get(number, RELEASES[number][1])

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        return self.fetched(address)[first_byte:last_byte + 1]

    def fetched(self, address: str) -> bytes:
        self.asked.append(address)
        if address == RELEASES_ADDRESS:
            return json.dumps({
                str(number): {
                    "itemTitle": f"World Imagery (Wayback {published})",
                    "itemURL": IMAGERY_ADDRESS.replace("{number}", str(number)),
                    "metadataLayerUrl": METADATA_ADDRESS.replace("{number}", str(number)),
                } for number, (published, _) in RELEASES.items()}).encode()
        if _TERRAIN_TILE.fullmatch(address):
            return terrain_tile()
        metadata = _METADATA.fullmatch(address)
        if metadata is not None:
            number, layer = int(metadata.group(1)), int(metadata.group(2))
            assert layer == METADATA_LAYER_OF_THE_IMAGERY_ZOOM
            longitude, latitude = (float(part) for part in urllib.parse.parse_qs(
                metadata.group(3))["geometry"][0].split(","))
            place = MapTile.holding(latitude, longitude, IMAGERY_ZOOM)
            taken = TAKEN[self._picture(number, place.x, place.y)]
            return json.dumps({"features": [{"attributes": {"SRC_DATE2": int(datetime(
                taken.year, taken.month, taken.day, tzinfo=UTC).timestamp() * 1000)}}]}).encode()
        held = _TILES_HELD.fullmatch(address)
        if held is not None:
            _, level, _, _, across, down = (int(part) for part in held.groups())
            return json.dumps({
                "data": [int(level <= self._sharpest_zoom)] * (across * down),
                "valid": True}).encode()
        served = _SERVED_TILE.fullmatch(address)
        if served is not None:
            level, column, row = (int(part) for part in served.groups()[1:])
            if level > self._sharpest_zoom:
                raise LookupError(f"{address}: HTTP 404")
            if served.group(1) == "tms":
                row = 2**level - 1 - row
            return _png(_painted(TILE_SERVER_S_PICTURE, column, row))
        tile = _MAP_TILE.fullmatch(address)
        if tile is None:
            raise LookupError(address)
        number, level, row, column = (int(part) for part in tile.groups())
        if level > self._sharpest_zoom:
            raise LookupError(f"{address}: HTTP 404")
        painted = _painted(self._picture(number, column, row), column, row)
        painted[0, 0] = (number % 256, number // 256 % 256, 0)
        return _png(painted)
