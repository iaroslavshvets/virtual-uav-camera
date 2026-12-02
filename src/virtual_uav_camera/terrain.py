"""Terrain fetched for a world: Terrarium elevation tiles, kept in the world's folder as the
web served them."""
from __future__ import annotations

from pathlib import Path
from typing import cast

import numpy as np
import numpy.typing as npt

from .map_tiles import MAP_TILE_SIDE_PX, MapTile, map_tiles_touching
from .mapped_ground import MappedGround
from .web import Web

TERRAIN_ADDRESS = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium"
TERRAIN_FOLDER = "terrain"
TERRAIN_ZOOM = 12
TERRAIN_FILE_NAME = "terrarium_{zoom}_{x}_{y}.png"
ELEVATION_M_PER_RED = 256.0
ELEVATION_M_PER_GREEN = 1.0
ELEVATION_M_PER_BLUE = 1.0 / 256.0
ELEVATION_M_OFFSET = -32768.0
PIXEL_CENTRE = 0.5
# OpenCV decodes a colour picture as blue, green, red.
BLUE_CHANNEL, GREEN_CHANNEL, RED_CHANNEL = 0, 1, 2


class Terrain:
    """Elevation above sea level anywhere, from tiles fetched as their ground is first asked
    about. A place between pixel centres has the elevation blended across them; one past a
    tile's outermost centres has the edge pixel's."""

    def __init__(self, web: Web) -> None:
        self._web = web
        self._tiles: dict[MapTile, bytes] = {}
        self._elevations: dict[MapTile, npt.NDArray[np.float64]] = {}

    def elevation_m_at(self, latitude_deg: float, longitude_deg: float) -> float:
        tile = MapTile.holding(latitude_deg, longitude_deg, TERRAIN_ZOOM)
        elevations = self._elevations_of(tile)
        across, down = tile.pixel_of(latitude_deg, longitude_deg)
        last = MAP_TILE_SIDE_PX - 1
        x = min(max(across - PIXEL_CENTRE, 0.0), float(last))
        y = min(max(down - PIXEL_CENTRE, 0.0), float(last))
        west, north = int(x), int(y)
        east, south = min(west + 1, last), min(north + 1, last)
        toward_east, toward_south = x - west, y - north
        northern = (float(elevations[north, west]) * (1.0 - toward_east)
                    + float(elevations[north, east]) * toward_east)
        southern = (float(elevations[south, west]) * (1.0 - toward_east)
                    + float(elevations[south, east]) * toward_east)
        return northern * (1.0 - toward_south) + southern * toward_south

    def keep_under(self, ground: MappedGround, world: Path) -> int:
        """Write the tiles under ``ground`` into the world's terrain folder; how many."""
        folder = world / TERRAIN_FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        tiles = sorted(map_tiles_touching(ground, TERRAIN_ZOOM))
        for tile in tiles:
            (folder / TERRAIN_FILE_NAME.format(zoom=tile.zoom, x=tile.x, y=tile.y)).write_bytes(
                self._tile(tile))
        return len(tiles)

    def _tile(self, tile: MapTile) -> bytes:
        if tile not in self._tiles:
            self._tiles[tile] = self._web.fetched(
                f"{TERRAIN_ADDRESS}/{tile.zoom}/{tile.x}/{tile.y}.png")
        return self._tiles[tile]

    def _elevations_of(self, tile: MapTile) -> npt.NDArray[np.float64]:
        if tile not in self._elevations:
            import cv2

            decoded = cv2.imdecode(
                np.frombuffer(self._tile(tile), np.uint8), cv2.IMREAD_COLOR)
            if decoded is None or decoded.shape[:2] != (MAP_TILE_SIDE_PX, MAP_TILE_SIDE_PX):
                raise ValueError(f"terrain tile {tile.x}, {tile.y} is not a picture of "
                                 f"{MAP_TILE_SIDE_PX} pixels a side")
            colours = cast(npt.NDArray[np.uint8], decoded).astype(np.float64)
            self._elevations[tile] = (
                colours[:, :, RED_CHANNEL] * ELEVATION_M_PER_RED
                + colours[:, :, GREEN_CHANNEL] * ELEVATION_M_PER_GREEN
                + colours[:, :, BLUE_CHANNEL] * ELEVATION_M_PER_BLUE
                + ELEVATION_M_OFFSET)
        return self._elevations[tile]
