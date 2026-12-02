"""A UTM zone: the flat grid of eastings and northings that Sentinel-2's pictures are laid on."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .arrays import FloatArray

WGS84_EQUATORIAL_RADIUS_M = 6_378_137.0
WGS84_FLATTENING = 1.0 / 298.257223563
SCALE_ON_THE_CENTRAL_MERIDIAN = 0.9996
EASTING_OF_THE_CENTRAL_MERIDIAN_M = 500_000.0
NORTHING_OF_THE_EQUATOR_IN_THE_SOUTH_M = 10_000_000.0
ZONE_WIDTH_DEG = 6.0
WEST_EDGE_OF_ZONE_ONE_DEG = -180.0
FIRST_ZONE, LAST_ZONE = 1, 60
NORTHERN_ZONES_EPSG = 32600
SOUTHERN_ZONES_EPSG = 32700


@dataclass(frozen=True)
class UtmZone:
    number: int
    northern: bool

    @classmethod
    def of_epsg(cls, code: int) -> UtmZone:
        """The zone an EPSG code of the WGS 84 UTM family names."""
        for first_code, northern in ((NORTHERN_ZONES_EPSG, True), (SOUTHERN_ZONES_EPSG, False)):
            if FIRST_ZONE <= code - first_code <= LAST_ZONE:
                return cls(code - first_code, northern)
        raise ValueError(f"EPSG:{code} is no WGS 84 UTM zone")

    def eastings_and_northings_m(self, latitudes_deg: FloatArray,
                                 longitudes_deg: FloatArray) -> tuple[FloatArray, FloatArray]:
        """Where the places lie on the zone's grid, by Krüger's series for the transverse
        Mercator projection, good to a millimetre anywhere a zone is used."""
        third_flattening = WGS84_FLATTENING / (2.0 - WGS84_FLATTENING)
        n = third_flattening
        rectifying_radius_m = WGS84_EQUATORIAL_RADIUS_M / (1.0 + n) * (
            1.0 + n**2 / 4.0 + n**4 / 64.0)
        series = (n / 2.0 - 2.0 * n**2 / 3.0 + 5.0 * n**3 / 16.0,
                  13.0 * n**2 / 48.0 - 3.0 * n**3 / 5.0,
                  61.0 * n**3 / 240.0)
        from_the_central_meridian = np.radians(longitudes_deg - self._central_meridian_deg)
        latitudes = np.radians(latitudes_deg)
        eccentricity = 2.0 * math.sqrt(n) / (1.0 + n)
        conformal_tangent = np.sinh(
            np.arctanh(np.sin(latitudes))
            - eccentricity * np.arctanh(eccentricity * np.sin(latitudes)))
        along = np.arctan2(conformal_tangent, np.cos(from_the_central_meridian))
        across = np.arctanh(
            np.sin(from_the_central_meridian) / np.sqrt(1.0 + conformal_tangent**2))
        eastings_m = EASTING_OF_THE_CENTRAL_MERIDIAN_M + (
            SCALE_ON_THE_CENTRAL_MERIDIAN * rectifying_radius_m * (across + sum(
                term * np.cos(2.0 * order * along) * np.sinh(2.0 * order * across)
                for order, term in enumerate(series, start=1))))
        northings_m = SCALE_ON_THE_CENTRAL_MERIDIAN * rectifying_radius_m * (along + sum(
            term * np.sin(2.0 * order * along) * np.cosh(2.0 * order * across)
            for order, term in enumerate(series, start=1)))
        if not self.northern:
            northings_m = northings_m + NORTHING_OF_THE_EQUATOR_IN_THE_SOUTH_M
        return eastings_m, northings_m

    @property
    def _central_meridian_deg(self) -> float:
        return WEST_EDGE_OF_ZONE_ONE_DEG + ZONE_WIDTH_DEG * (self.number - 0.5)
