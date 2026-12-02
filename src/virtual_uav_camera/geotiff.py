"""A GeoTIFF kept in tiles on the web, read a tile at a time: how Sentinel-2's pictures are
published. Only what those pictures are is read: little-endian, 8 bits a sample, deflated
after horizontal differencing, laid north-up on a UTM zone."""
from __future__ import annotations

import struct
import zlib

import numpy as np

from .arrays import FloatArray, UInt8Array
from .utm import UtmZone
from .web import Web

LITTLE_ENDIAN_TIFF = b"II*\x00"
# A published picture keeps its directories at its start; this much holds them.
HEADER_BYTES = 16_384
FIRST_DIRECTORY_AT = 4
ENTRY_BYTES = 12
BYTE, ASCII, SHORT, LONG, RATIONAL, DOUBLE = 1, 2, 3, 4, 5, 12
BYTES_OF = {BYTE: 1, ASCII: 1, SHORT: 2, LONG: 4, RATIONAL: 8, DOUBLE: 8}
LETTER_OF = {BYTE: "B", SHORT: "H", LONG: "I", DOUBLE: "d"}
HELD_IN_THE_ENTRY_BYTES = 4
WIDTH, HEIGHT, BITS_A_SAMPLE, COMPRESSION, SAMPLES = 256, 257, 258, 259, 277
PREDICTOR, TILE_WIDTH, TILE_HEIGHT, TILE_OFFSETS, TILE_BYTES = 317, 322, 323, 324, 325
PIXEL_SCALE, TIEPOINT, GEOKEYS = 33550, 33922, 34735
DEFLATE = 8
HORIZONTAL_DIFFERENCING = 2
EIGHT_BITS = 8
PROJECTED_CRS_GEOKEY = 3072
GEOKEYS_HEADER_VALUES = 4
VALUES_A_GEOKEY = 4
TIEPOINT_EASTING, TIEPOINT_NORTHING = 3, 4
NO_DATA = 0

Tags = dict[int, tuple[float, ...]]


class TiledGeoTiff:
    """One picture: where it lies on its UTM zone, and its pixels, fetched a tile at a time
    as they are asked for and kept."""

    def __init__(self, web: Web, address: str, tags: Tags) -> None:
        self._web = web
        self._address = address
        self.width_px = int(_one(tags, WIDTH))
        self.height_px = int(_one(tags, HEIGHT))
        self.samples = int(tags.get(SAMPLES, (1,))[0])
        self._tile_width_px = int(_one(tags, TILE_WIDTH))
        self._tile_height_px = int(_one(tags, TILE_HEIGHT))
        self._tile_offsets = tuple(int(offset) for offset in tags[TILE_OFFSETS])
        self._tile_bytes = tuple(int(count) for count in tags[TILE_BYTES])
        self._differenced = int(tags.get(PREDICTOR, (1,))[0]) == HORIZONTAL_DIFFERENCING
        self._tiles: dict[int, UInt8Array] = {}
        self.metres_a_pixel = float(tags[PIXEL_SCALE][0])
        self.west_m = float(tags[TIEPOINT][TIEPOINT_EASTING])
        self.north_m = float(tags[TIEPOINT][TIEPOINT_NORTHING])
        self.zone = UtmZone.of_epsg(_projected_crs(tags[GEOKEYS]))

    @classmethod
    def on(cls, web: Web, address: str) -> TiledGeoTiff:
        header = web.fetched_part(address, 0, HEADER_BYTES - 1)
        if header[:len(LITTLE_ENDIAN_TIFF)] != LITTLE_ENDIAN_TIFF:
            raise ValueError(f"{address} is no little-endian TIFF")
        tags = _first_directory(web, address, header)
        if (int(_one(tags, COMPRESSION)) != DEFLATE
                or any(int(bits) != EIGHT_BITS for bits in tags[BITS_A_SAMPLE])
                or TILE_OFFSETS not in tags):
            raise ValueError(f"{address} is not kept in deflated tiles of 8 bits a sample")
        return cls(web, address, tags)

    def pixels_of(self, latitudes_deg: FloatArray,
                  longitudes_deg: FloatArray) -> tuple[FloatArray, FloatArray]:
        """The columns and rows of the picture the places' ground lies at, counted from its
        north-west corner and so half a pixel more than the pixel's own number at its
        centre."""
        eastings_m, northings_m = self.zone.eastings_and_northings_m(latitudes_deg, longitudes_deg)
        return ((eastings_m - self.west_m) / self.metres_a_pixel,
                (self.north_m - northings_m) / self.metres_a_pixel)

    def window(self, left_px: int, top_px: int, width_px: int, height_px: int) -> UInt8Array:
        """The pixels of the window, row by row; no data where it reaches past the picture."""
        window = np.full((height_px, width_px, self.samples), NO_DATA, np.uint8)
        left, top = max(left_px, 0), max(top_px, 0)
        right = min(left_px + width_px, self.width_px)
        bottom = min(top_px + height_px, self.height_px)
        for tile_row in range(top // self._tile_height_px, -(-bottom // self._tile_height_px)):
            for tile_column in range(left // self._tile_width_px,
                                     -(-right // self._tile_width_px)):
                tile_left = tile_column * self._tile_width_px
                tile_top = tile_row * self._tile_height_px
                from_left, from_top = max(left, tile_left), max(top, tile_top)
                to_right = min(right, tile_left + self._tile_width_px)
                to_bottom = min(bottom, tile_top + self._tile_height_px)
                window[from_top - top_px:to_bottom - top_px,
                       from_left - left_px:to_right - left_px] = self._tile(
                    tile_column, tile_row)[from_top - tile_top:to_bottom - tile_top,
                                           from_left - tile_left:to_right - tile_left]
        return window

    def _tile(self, column: int, row: int) -> UInt8Array:
        tiles_across = -(-self.width_px // self._tile_width_px)
        number = row * tiles_across + column
        if number not in self._tiles:
            first_byte = self._tile_offsets[number]
            deflated = self._web.fetched_part(
                self._address, first_byte, first_byte + self._tile_bytes[number] - 1)
            stored = np.frombuffer(zlib.decompress(deflated), np.uint8).reshape(
                self._tile_height_px, self._tile_width_px, self.samples)
            self._tiles[number] = (
                np.cumsum(stored, axis=1, dtype=np.uint8) if self._differenced else stored)
        return self._tiles[number]


def _first_directory(web: Web, address: str, header: bytes) -> Tags:
    directory_at = int(struct.unpack_from("<I", header, FIRST_DIRECTORY_AT)[0])
    entries = int(struct.unpack_from("<H", header, directory_at)[0])
    tags: Tags = {}
    for entry in range(entries):
        tag, kind, count, where = struct.unpack_from(
            "<HHI4s", header, directory_at + 2 + ENTRY_BYTES * entry)
        if kind not in LETTER_OF:
            continue
        size = BYTES_OF[kind] * count
        if size <= HELD_IN_THE_ENTRY_BYTES:
            stored = bytes(where[:size])
        else:
            first_byte = int(struct.unpack("<I", where)[0])
            stored = (header[first_byte:first_byte + size]
                      if first_byte + size <= len(header)
                      else web.fetched_part(address, first_byte, first_byte + size - 1))
        tags[int(tag)] = struct.unpack("<" + LETTER_OF[kind] * count, stored)
    return tags


def _one(tags: Tags, tag: int) -> float:
    if tag not in tags:
        raise ValueError(f"the TIFF holds no tag {tag}")
    return tags[tag][0]


def _projected_crs(geokeys: tuple[float, ...]) -> int:
    for key_at in range(GEOKEYS_HEADER_VALUES, len(geokeys), VALUES_A_GEOKEY):
        if int(geokeys[key_at]) == PROJECTED_CRS_GEOKEY:
            return int(geokeys[key_at + VALUES_A_GEOKEY - 1])
    raise ValueError("the TIFF does not say which projection it is laid on")
