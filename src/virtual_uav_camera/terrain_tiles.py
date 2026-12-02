"""A world's terrain tiles, read back from its folder: the elevation under the ground the
camera draws. Elevation is blended across the pixels a position falls between and held at a
tile's edge pixels.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import cast

import numpy as np

from .arrays import Float32Array, FloatArray, IntArray, UInt8Array
from .map_tiles import MAP_TILE_SIDE_PX
from .terrain import (
    ELEVATION_M_OFFSET,
    ELEVATION_M_PER_BLUE,
    ELEVATION_M_PER_GREEN,
    ELEVATION_M_PER_RED,
    TERRAIN_FILE_NAME,
    TERRAIN_FOLDER,
    TERRAIN_ZOOM,
)

_TILE_FILE_NAME = re.compile(
    re.escape(TERRAIN_FILE_NAME)
    .replace(re.escape("{zoom}"), str(TERRAIN_ZOOM))
    .replace(re.escape("{x}"), r"(?P<x>\d+)")
    .replace(re.escape("{y}"), r"(?P<y>\d+)"))
WORLD_SIDE_PX = MAP_TILE_SIDE_PX * 2**TERRAIN_ZOOM
# Web Mercator ends short of the poles, where its northing runs to infinity.
WEB_MERCATOR_SINE_LIMIT = 0.9999
HALF_TURN_DEG = 180.0
FULL_TURN_DEG = 360.0
PIXEL_CENTRE = 0.5
# Web Mercator's northing counts down from the top of the world; the equator is half way.
EQUATOR_SHARE_OF_THE_WORLD = 0.5
# OpenCV decodes a colour picture as blue, green, red.
BLUE_CHANNEL, GREEN_CHANNEL, RED_CHANNEL = 0, 1, 2

TileIndex = tuple[int, int]
#: The terrain elevation above mean sea level at a latitude and longitude, in degrees.
TerrainMslAt = Callable[[float, float], float]


class TerrainTiles:
    """Elevation above mean sea level over the ground the folder's tiles cover; ground none of
    them covers has none (NaN). A tile is decoded when a position first falls on it."""

    def __init__(self, folder: Path) -> None:
        self._paths: dict[TileIndex, Path] = {}
        for path in sorted(folder.iterdir()) if folder.is_dir() else ():
            named = _TILE_FILE_NAME.fullmatch(path.name)
            if named is not None:
                self._paths[(int(named["x"]), int(named["y"]))] = path
        if not self._paths:
            raise ValueError(f"{folder} holds no terrain tile")
        self._elevations: dict[TileIndex, Float32Array] = {}

    def elevation_m_at(self, latitude_deg: float, longitude_deg: float) -> float:
        return float(self.elevations_m_at(
            np.array([latitude_deg], np.float64), np.array([longitude_deg], np.float64))[0])

    def elevations_m_at(self, latitudes_deg: FloatArray,
                        longitudes_deg: FloatArray) -> FloatArray:
        """The elevation at each position, in the shape the positions come in."""
        every_latitude_deg: FloatArray = latitudes_deg.reshape(-1)
        every_longitude_deg: FloatArray = longitudes_deg.reshape(-1)
        world_x: FloatArray = (every_longitude_deg + HALF_TURN_DEG) / FULL_TURN_DEG * WORLD_SIDE_PX
        sine: FloatArray = np.clip(
            np.sin(np.radians(every_latitude_deg)),
            -WEB_MERCATOR_SINE_LIMIT, WEB_MERCATOR_SINE_LIMIT)
        world_y: FloatArray = (
            EQUATOR_SHARE_OF_THE_WORLD
            - np.log((1.0 + sine) / (1.0 - sine)) / (4.0 * math.pi)) * WORLD_SIDE_PX
        tile_x: IntArray = np.floor(world_x / MAP_TILE_SIDE_PX).astype(np.intp)
        tile_y: IntArray = np.floor(world_y / MAP_TILE_SIDE_PX).astype(np.intp)
        elevations: FloatArray = np.full(every_latitude_deg.size, math.nan, np.float64)
        tiles_across_the_world = 2**TERRAIN_ZOOM
        tiles_touched: IntArray = np.unique(tile_x * tiles_across_the_world + tile_y)
        for touched in tiles_touched.tolist():
            tile: TileIndex = divmod(int(touched), tiles_across_the_world)
            tile_elevations = self._elevations_of(tile)
            if tile_elevations is None:
                continue
            on_tile = (tile_x == tile[0]) & (tile_y == tile[1])
            elevations[on_tile] = _blended(
                tile_elevations,
                world_x[on_tile] - tile[0] * MAP_TILE_SIDE_PX,
                world_y[on_tile] - tile[1] * MAP_TILE_SIDE_PX)
        return elevations.reshape(latitudes_deg.shape)

    def _elevations_of(self, tile: TileIndex) -> Float32Array | None:
        if tile not in self._paths:
            return None
        decoded = self._elevations.get(tile)
        if decoded is None:
            decoded = _decoded(self._paths[tile])
            self._elevations[tile] = decoded
        return decoded


def _decoded(path: Path) -> Float32Array:
    import cv2

    pixels = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if pixels is None or pixels.shape[:2] != (MAP_TILE_SIDE_PX, MAP_TILE_SIDE_PX):
        raise ValueError(f"{path} is not a terrain tile of {MAP_TILE_SIDE_PX} pixels a side")
    colours: Float32Array = cast(UInt8Array, pixels).astype(np.float32)
    return cast(Float32Array, (
        colours[:, :, RED_CHANNEL] * np.float32(ELEVATION_M_PER_RED)
        + colours[:, :, GREEN_CHANNEL] * np.float32(ELEVATION_M_PER_GREEN)
        + colours[:, :, BLUE_CHANNEL] * np.float32(ELEVATION_M_PER_BLUE)
        + np.float32(ELEVATION_M_OFFSET)))


def _blended(tile_elevations: Float32Array, in_tile_x: FloatArray,
             in_tile_y: FloatArray) -> FloatArray:
    """The tile's elevation at positions given in its own pixels, blended across the four
    pixel centres around each and held at the tile's edge pixels."""
    last = MAP_TILE_SIDE_PX - 1
    x: FloatArray = np.clip(in_tile_x - PIXEL_CENTRE, 0.0, float(last))
    y: FloatArray = np.clip(in_tile_y - PIXEL_CENTRE, 0.0, float(last))
    west: IntArray = np.floor(x).astype(np.intp)
    north: IntArray = np.floor(y).astype(np.intp)
    east: IntArray = np.minimum(west + 1, last)
    south: IntArray = np.minimum(north + 1, last)
    toward_east: FloatArray = x - west
    toward_south: FloatArray = y - north
    north_west: FloatArray = tile_elevations[north, west].astype(np.float64)
    north_east: FloatArray = tile_elevations[north, east].astype(np.float64)
    south_west: FloatArray = tile_elevations[south, west].astype(np.float64)
    south_east: FloatArray = tile_elevations[south, east].astype(np.float64)
    return ((north_west * (1.0 - toward_east) + north_east * toward_east) * (1.0 - toward_south)
            + (south_west * (1.0 - toward_east) + south_east * toward_east) * toward_south)


def terrain_tiles_of(imagery_folder: Path) -> TerrainTiles | None:
    """The terrain tiles beside the imagery in a camera world's folder; None for a folder that
    holds none, whose ground the simulator draws level."""
    folder = imagery_folder / TERRAIN_FOLDER
    return TerrainTiles(folder) if folder.is_dir() else None


def ground_under_the_aircraft(terrain: TerrainTiles | None,
                              elsewhere: TerrainMslAt) -> TerrainMslAt:
    """The elevation of the ground a simulated aircraft's height is taken above: the terrain
    tiles', which is the ground the camera draws, and ``elsewhere``'s where they hold none
    or the world has none."""
    if terrain is None:
        return elsewhere

    def ground_msl_at(latitude_deg: float, longitude_deg: float) -> float:
        on_the_tiles_m = terrain.elevation_m_at(latitude_deg, longitude_deg)
        if math.isnan(on_the_tiles_m):
            return elsewhere(latitude_deg, longitude_deg)
        return on_the_tiles_m

    return ground_msl_at
