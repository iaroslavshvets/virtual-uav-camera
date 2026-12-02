"""Pretend Sentinel-2 pictures for the tests: GeoTIFFs kept in tiles as the
real ones are published, and the catalogue's answer to a search for them."""
from __future__ import annotations

import json
import struct
import urllib.parse
import zlib
from dataclasses import dataclass
from datetime import UTC, date, datetime

import numpy as np

from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.sentinel import SEARCH_ADDRESS
from virtual_uav_camera.web import Web

SHORT, LONG, DOUBLE = 3, 4, 12
PICTURES_ADDRESS = "https://pictures.test/"
BYTES_OF = {SHORT: 2, LONG: 4, DOUBLE: 8}
LETTER_OF = {SHORT: "H", LONG: "I", DOUBLE: "d"}
DEFLATE = 8
HORIZONTAL_DIFFERENCING = 2
PROJECTED_CRS_GEOKEY = 3072
GEOKEYS_HEADER = (1, 1, 0, 1)
TIFF_HEADER_BYTES = 8
IFD_ENTRY_BYTES = 12
NO_DATA = 0
VEGETATION, CLOUD = 4, 9


def geotiff(pixels: UInt8Array, *, west_m: float, north_m: float, metres_a_pixel: float,
            epsg: int, tile_px: int = 64, compression: int = DEFLATE) -> bytes:
    """The picture as a little-endian GeoTIFF in square tiles, deflated after horizontal
    differencing, whose north-west corner lies at ``west_m`` and ``north_m`` of its UTM zone."""
    samples = 1 if pixels.ndim == 2 else pixels.shape[2]
    height_px, width_px = pixels.shape[:2]
    stored = pixels.reshape(height_px, width_px, samples)
    tiles: list[bytes] = []
    for top in range(0, height_px, tile_px):
        for left in range(0, width_px, tile_px):
            tile = np.zeros((tile_px, tile_px, samples), np.uint8)
            held = stored[top:top + tile_px, left:left + tile_px]
            tile[:held.shape[0], :held.shape[1]] = held
            differenced = tile.copy()
            differenced[:, 1:] = tile[:, 1:] - tile[:, :-1]
            tiles.append(zlib.compress(differenced.tobytes()))
    entries: list[tuple[int, int, tuple[float, ...]]] = [
        (256, LONG, (width_px,)), (257, LONG, (height_px,)),
        (258, SHORT, (8,) * samples), (259, SHORT, (compression,)),
        (262, SHORT, (2 if samples == 3 else 1,)), (277, SHORT, (samples,)),
        (284, SHORT, (1,)), (317, SHORT, (HORIZONTAL_DIFFERENCING,)),
        (322, SHORT, (tile_px,)), (323, SHORT, (tile_px,)),
        (324, LONG, (0,) * len(tiles)), (325, LONG, tuple(len(tile) for tile in tiles)),
        (33550, DOUBLE, (metres_a_pixel, metres_a_pixel, 0.0)),
        (33922, DOUBLE, (0.0, 0.0, 0.0, west_m, north_m, 0.0)),
        (34735, SHORT, (*GEOKEYS_HEADER, PROJECTED_CRS_GEOKEY, 0, 1, epsg)),
    ]
    directory_bytes = 2 + IFD_ENTRY_BYTES * len(entries) + 4
    kept_apart_from = TIFF_HEADER_BYTES + directory_bytes
    kept_apart_bytes = sum(BYTES_OF[kind] * len(values) for _, kind, values in entries
                           if BYTES_OF[kind] * len(values) > 4)
    first_tile_at = kept_apart_from + kept_apart_bytes
    tile_offsets: list[int] = []
    for _ in tiles:
        tile_offsets.append(first_tile_at + sum(len(before) for before in tiles[:len(tile_offsets)]))
    directory = struct.pack("<H", len(entries))
    kept_apart = b""
    for tag, kind, values in entries:
        if tag == 324:
            values = tuple(tile_offsets)
        packed = struct.pack("<" + LETTER_OF[kind] * len(values), *values)
        if len(packed) <= 4:
            where = packed.ljust(4, b"\0")
        else:
            where = struct.pack("<I", kept_apart_from + len(kept_apart))
            kept_apart += packed
        directory += struct.pack("<HHI", tag, kind, len(values)) + where
    directory += struct.pack("<I", 0)
    return (b"II" + struct.pack("<HI", 42, TIFF_HEADER_BYTES) + directory + kept_apart
            + b"".join(tiles))


@dataclass(frozen=True)
class PretendPicture:
    """One Sentinel-2 picture: when it was taken, its true colour, and what each of its
    pixels was classified as."""

    name: str
    taken: datetime
    true_colour: bytes
    classification: bytes
    sun_elevation_deg: float = 55.0

    @property
    def true_colour_address(self) -> str:
        return f"{PICTURES_ADDRESS}{self.name}/TCI.tif"

    @property
    def classification_address(self) -> str:
        return f"{PICTURES_ADDRESS}{self.name}/SCL.tif"


class PretendSentinel:
    """A web that holds some Sentinel-2 pictures: it answers the catalogue's search for the
    pictures taken between two days, ``a_page`` of them at a time, and serves each picture's
    files by the part."""

    def __init__(self, *pictures: PretendPicture, a_page: int = 100) -> None:
        self._pictures = pictures
        self._a_page = a_page
        self.searched: list[dict[str, str]] = []
        self.parts_asked: list[tuple[str, int, int]] = []

    def fetched(self, address: str) -> bytes:
        search, _, asked = address.partition("?")
        if search != SEARCH_ADDRESS:
            raise LookupError(address)
        query = {name: values[0] for name, values in urllib.parse.parse_qs(asked).items()}
        self.searched.append(query)
        first, last = (datetime.fromisoformat(moment) for moment in query["datetime"].split("/"))
        found = [picture for picture in self._pictures if first <= picture.taken <= last]
        skipped = int(query.get("skipped", "0"))
        answer: dict[str, object] = {"features": [{
            "id": picture.name,
            "properties": {"datetime": picture.taken.isoformat().replace("+00:00", "Z"),
                           "view:sun_elevation": picture.sun_elevation_deg},
            "assets": {"visual": {"href": picture.true_colour_address},
                       "scl": {"href": picture.classification_address}},
        } for picture in found[skipped:skipped + self._a_page]], "links": []}
        if skipped + self._a_page < len(found):
            answer["links"] = [{"rel": "next", "href": f"{SEARCH_ADDRESS}?" + urllib.parse.urlencode(
                query | {"skipped": str(skipped + self._a_page)})}]
        return json.dumps(answer).encode()

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        self.parts_asked.append((address, first_byte, last_byte))
        for picture in self._pictures:
            if address == picture.true_colour_address:
                return picture.true_colour[first_byte:last_byte + 1]
            if address == picture.classification_address:
                return picture.classification[first_byte:last_byte + 1]
        raise LookupError(address)


EPSG = 32635
# The small route's ground lies well inside this square of its UTM zone.
WEST_M, NORTH_M = 714_000.0, 5_636_000.0
PICTURE_SIDE_M = 12_000.0
TRUE_COLOUR_M_A_PIXEL = 10.0
CLASSIFICATION_M_A_PIXEL = 20.0
SUMMER_GREEN = (60, 120, 30)
SUMMER_GREEN_ON_A_CAMERA = (132.1, 181.0, 96.4)
AUTUMN_BROWN = (120, 90, 40)
AUTUMN_BROWN_ON_A_CAMERA = (181.0, 158.8, 109.9)
# Two pictures of one day overlap by more than a picture tile is wide.
MIDDLE_OF_THE_GROUND_M = 720_500.0
OVERLAP_EITHER_SIDE_M = 1_200.0
CLOUD_PATTERN_PIXELS = 1000


def a_picture_taken(day: date, colour: tuple[int, int, int] = SUMMER_GREEN, *,
           cloud_share: float = 0.0, held_from_m: float = WEST_M,
           held_to_m: float = WEST_M + PICTURE_SIDE_M, name: str | None = None,
           another_colour_east_of: tuple[float, tuple[int, int, int]] | None = None,
           ) -> PretendPicture:
    """A picture of one colour, with cloud over ``cloud_share`` of its pixels, spread evenly,
    and no data west of ``held_from_m`` or east of ``held_to_m``. East of an easting it may
    be of another colour."""
    def painted(value: tuple[int, ...], metres_a_pixel: float) -> UInt8Array:
        side_px = round(PICTURE_SIDE_M / metres_a_pixel)
        picture = np.empty((side_px, side_px, len(value)), np.uint8)
        picture[:] = value
        if another_colour_east_of is not None and len(value) == len(another_colour_east_of[1]):
            picture[:, round((another_colour_east_of[0] - WEST_M) / metres_a_pixel):] = (
                another_colour_east_of[1])
        picture[:, :round((held_from_m - WEST_M) / metres_a_pixel)] = NO_DATA
        picture[:, round((held_to_m - WEST_M) / metres_a_pixel):] = NO_DATA
        return picture

    classes = painted((VEGETATION,), CLASSIFICATION_M_A_PIXEL)
    rows, columns = np.mgrid[0:classes.shape[0], 0:classes.shape[1]]
    under_cloud = (rows * 7 + columns * 13) % CLOUD_PATTERN_PIXELS < cloud_share * CLOUD_PATTERN_PIXELS
    classes[under_cloud & (classes[..., 0] != NO_DATA)] = CLOUD

    def stored(picture: UInt8Array, metres_a_pixel: float) -> bytes:
        return geotiff(picture, west_m=WEST_M, north_m=NORTH_M, metres_a_pixel=metres_a_pixel,
                       epsg=EPSG, tile_px=256)

    return PretendPicture(
        name or f"picture-of-{day.isoformat()}",
        datetime(day.year, day.month, day.day, 9, 16, tzinfo=UTC),
        stored(painted(colour, TRUE_COLOUR_M_A_PIXEL), TRUE_COLOUR_M_A_PIXEL),
        stored(classes[..., 0], CLASSIFICATION_M_A_PIXEL), sun_elevation_deg=58.7)


class PretendGroundAndSentinel:
    """The pretend web of the ground's imagery and terrain, with Sentinel-2's pictures at
    their own addresses."""

    def __init__(self, sentinel: PretendSentinel, ground: Web) -> None:
        self.sentinel = sentinel
        self._ground = ground

    def fetched(self, address: str) -> bytes:
        if address.startswith(SEARCH_ADDRESS):
            return self.sentinel.fetched(address)
        return self._ground.fetched(address)

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        if address.startswith(PICTURES_ADDRESS):
            return self.sentinel.fetched_part(address, first_byte, last_byte)
        return self._ground.fetched_part(address, first_byte, last_byte)
