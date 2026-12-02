"""A route as it is planned to be flown: where along it the aircraft is, how high
above the ground, and heading where."""
from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .places import bearing_rad, metres_between
from .pose import Pose
from .route import AltitudeFrame, RoutePoint

LOWEST_MAPPED_AGL_M = 30.0
CLEAR_OF_THE_LAST_POINT_M = 1.0
FULL_TURN_DEG = 360.0

#: The terrain's elevation above sea level at a latitude and longitude, in degrees.
TerrainAt = Callable[[float, float], float]


def above_sea_level_m(point: RoutePoint, home_terrain_m: float, terrain_at: TerrainAt) -> float:
    """The altitude a route point is flown at, whatever frame its waypoint gives it in."""
    if point.frame is AltitudeFrame.ABOVE_SEA_LEVEL:
        return point.altitude_m
    if point.frame is AltitudeFrame.ABOVE_TERRAIN:
        return terrain_at(point.latitude_deg, point.longitude_deg) + point.altitude_m
    return home_terrain_m + point.altitude_m


@dataclass(frozen=True)
class _Leg:
    start: RoutePoint
    end: RoutePoint
    start_altitude_m: float
    end_altitude_m: float
    length_m: float
    heading_deg: float


@dataclass(frozen=True)
class PlannedFlight:
    """The legs of a route between the places it names, each flown straight and climbing or
    descending evenly, and the terrain under them."""

    legs: tuple[_Leg, ...]
    terrain_at: TerrainAt

    @classmethod
    def of(cls, route: Sequence[RoutePoint], terrain_at: TerrainAt) -> PlannedFlight:
        home_terrain_m = terrain_at(route[0].latitude_deg, route[0].longitude_deg)
        legs: list[_Leg] = []
        for start, end in itertools.pairwise(route):
            length_m = metres_between(
                start.latitude_deg, start.longitude_deg, end.latitude_deg, end.longitude_deg)
            if length_m < CLEAR_OF_THE_LAST_POINT_M:
                continue
            legs.append(_Leg(
                start, end,
                above_sea_level_m(start, home_terrain_m, terrain_at),
                above_sea_level_m(end, home_terrain_m, terrain_at),
                length_m,
                math.degrees(bearing_rad(start.latitude_deg, start.longitude_deg,
                                         end.latitude_deg, end.longitude_deg)) % FULL_TURN_DEG))
        if not legs:
            raise ValueError("a route that goes nowhere is not flown")
        return cls(tuple(legs), terrain_at)

    @property
    def length_m(self) -> float:
        return sum(leg.length_m for leg in self.legs)

    def track(self) -> list[tuple[float, float]]:
        """The latitude and longitude of every place the route turns at, in order."""
        return [(self.legs[0].start.latitude_deg, self.legs[0].start.longitude_deg),
                *((leg.end.latitude_deg, leg.end.longitude_deg) for leg in self.legs)]

    def pose_at(self, share: float) -> Pose:
        """The aircraft as planned once it has flown ``share`` of the route's length: level,
        heading along its leg, at the planned height and never below the lowest height the
        ground is mapped for."""
        flown_m = min(max(share, 0.0), 1.0) * self.length_m
        leg = self.legs[0]
        for following in self.legs[1:]:
            if flown_m <= leg.length_m:
                break
            flown_m -= leg.length_m
            leg = following
        along = min(flown_m / leg.length_m, 1.0)
        latitude = leg.start.latitude_deg + (leg.end.latitude_deg - leg.start.latitude_deg) * along
        longitude = (leg.start.longitude_deg
                     + (leg.end.longitude_deg - leg.start.longitude_deg) * along)
        altitude_m = leg.start_altitude_m + (leg.end_altitude_m - leg.start_altitude_m) * along
        return Pose(latitude, longitude,
                    max(LOWEST_MAPPED_AGL_M, altitude_m - self.terrain_at(latitude, longitude)),
                    leg.heading_deg)
