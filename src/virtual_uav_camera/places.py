"""Places on the ground a few kilometres apart, where the Earth is as good as flat."""
from __future__ import annotations

import math
from dataclasses import dataclass

MEAN_EARTH_RADIUS_M = 6_371_008.8
METRES_PER_DEGREE = math.pi * MEAN_EARTH_RADIUS_M / 180.0


def metres_between(latitude_deg: float, longitude_deg: float,
                   other_latitude_deg: float, other_longitude_deg: float) -> float:
    north_m, east_m = north_and_east_m(
        latitude_deg, longitude_deg, other_latitude_deg, other_longitude_deg)
    return math.hypot(north_m, east_m)


def north_and_east_m(latitude_deg: float, longitude_deg: float,
                     other_latitude_deg: float, other_longitude_deg: float) -> tuple[float, float]:
    """How far north and east of the first place the other one lies."""
    middle_latitude = math.radians((latitude_deg + other_latitude_deg) / 2.0)
    return ((other_latitude_deg - latitude_deg) * METRES_PER_DEGREE,
            (other_longitude_deg - longitude_deg) * METRES_PER_DEGREE * math.cos(middle_latitude))


def bearing_rad(latitude_deg: float, longitude_deg: float,
                other_latitude_deg: float, other_longitude_deg: float) -> float:
    north_m, east_m = north_and_east_m(
        latitude_deg, longitude_deg, other_latitude_deg, other_longitude_deg)
    return math.atan2(east_m, north_m)


def moved(latitude_deg: float, longitude_deg: float, bearing: float,
          metres: float) -> tuple[float, float]:
    """The place ``metres`` away on ``bearing``, in radians clockwise from north."""
    return (latitude_deg + metres * math.cos(bearing) / METRES_PER_DEGREE,
            longitude_deg + metres * math.sin(bearing) / (
                METRES_PER_DEGREE * math.cos(math.radians(latitude_deg))))


@dataclass(frozen=True)
class GroundBounds:
    """The stretch of the Earth between two latitudes and two longitudes, in degrees."""

    south_deg: float
    west_deg: float
    north_deg: float
    east_deg: float
