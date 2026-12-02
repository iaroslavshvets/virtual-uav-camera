"""Map tiles: the squares of the Web Mercator map the web's imagery and terrain are cut into."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .arrays import FloatArray
from .mapped_ground import MappedGround
from .places import METRES_PER_DEGREE, metres_between

MAP_TILE_SIDE_PX = 256
WGS84_EQUATORIAL_RADIUS_M = 6_378_137.0
HALF_TURN_DEG = 180.0
FULL_TURN_DEG = 360.0
PIXEL_CENTRE = 0.5


@dataclass(frozen=True)
class GroundSquare:
    """A north-up square of ground: where its centre is and how long its side."""

    latitude_deg: float
    longitude_deg: float
    side_m: float

    def places_of(self, side_px: int) -> tuple[FloatArray, FloatArray]:
        """The latitudes and longitudes of the centres of the pixels of a picture of the
        square ``side_px`` a side, cut from the Web Mercator map as map tiles are."""
        mercator_radians_a_pixel = self.side_m / side_px / (
            WGS84_EQUATORIAL_RADIUS_M * math.cos(math.radians(self.latitude_deg)))
        from_the_centre = (np.arange(side_px) + PIXEL_CENTRE - side_px / 2.0
                           ) * mercator_radians_a_pixel
        mercator_north = math.asinh(math.tan(math.radians(self.latitude_deg))) - from_the_centre
        latitudes_deg = np.degrees(np.arctan(np.sinh(mercator_north)))
        longitudes_deg = self.longitude_deg + np.degrees(from_the_centre)
        return (np.repeat(latitudes_deg[:, None], side_px, axis=1),
                np.repeat(longitudes_deg[None, :], side_px, axis=0))


@dataclass(frozen=True, order=True)
class MapTile:
    zoom: int
    x: int
    y: int

    @classmethod
    def holding(cls, latitude_deg: float, longitude_deg: float, zoom: int) -> MapTile:
        across, down = _in_map_tiles(latitude_deg, longitude_deg, zoom)
        return cls(zoom, math.floor(across), math.floor(down))

    def pixel_of(self, latitude_deg: float, longitude_deg: float) -> tuple[float, float]:
        """Where a place lies in this tile, in pixels across and down from its corner."""
        across, down = _in_map_tiles(latitude_deg, longitude_deg, self.zoom)
        return (across - self.x) * MAP_TILE_SIDE_PX, (down - self.y) * MAP_TILE_SIDE_PX

    def ground_square(self, side_tiles: int = 1) -> GroundSquare:
        """The ground under the block of ``side_tiles`` by ``side_tiles`` map tiles that has
        this one at its north-west corner."""
        tiles_across_the_world = 2**self.zoom
        latitude_deg = math.degrees(math.atan(math.sinh(
            math.pi * (1.0 - 2.0 * (self.y + side_tiles / 2.0) / tiles_across_the_world))))
        longitude_deg = ((self.x + side_tiles / 2.0) / tiles_across_the_world * FULL_TURN_DEG
                         - HALF_TURN_DEG)
        metres_per_tile = (2.0 * math.pi * WGS84_EQUATORIAL_RADIUS_M
                           * math.cos(math.radians(latitude_deg)) / tiles_across_the_world)
        return GroundSquare(latitude_deg, longitude_deg, metres_per_tile * side_tiles)


def _in_map_tiles(latitude_deg: float, longitude_deg: float, zoom: int) -> tuple[float, float]:
    tiles_across_the_world = 2**zoom
    return ((longitude_deg + HALF_TURN_DEG) / FULL_TURN_DEG * tiles_across_the_world,
            (1.0 - math.asinh(math.tan(math.radians(latitude_deg))) / math.pi) / 2.0
            * tiles_across_the_world)


def map_tiles_touching(ground: MappedGround, zoom: int) -> set[MapTile]:
    """Every map tile that holds some of the ground."""
    touching: set[MapTile] = set()
    for disc in ground.discs:
        north_south_deg = disc.radius_m / METRES_PER_DEGREE
        east_west_deg = north_south_deg / math.cos(math.radians(disc.latitude_deg))
        north_west = MapTile.holding(
            disc.latitude_deg + north_south_deg, disc.longitude_deg - east_west_deg, zoom)
        south_east = MapTile.holding(
            disc.latitude_deg - north_south_deg, disc.longitude_deg + east_west_deg, zoom)
        for x in range(north_west.x, south_east.x + 1):
            for y in range(north_west.y, south_east.y + 1):
                tile = MapTile(zoom, x, y)
                if tile in touching:
                    continue
                square = tile.ground_square()
                if metres_between(disc.latitude_deg, disc.longitude_deg, square.latitude_deg,
                                  square.longitude_deg) <= disc.radius_m + square.side_m * math.sqrt(0.5):
                    touching.add(tile)
    return touching
