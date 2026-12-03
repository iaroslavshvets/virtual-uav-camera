"""The ground a world holds: wherever the camera's frame can see from where the aircraft may
fly. That is off its route and above its planned height as far as the flight allowance lets
it, rolled as far as it rolls, and as far around the ground the camera looks at as the frame
reaches from there."""
from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass

from .places import bearing_rad, metres_between, moved
from .planned_flight import LOWEST_MAPPED_AGL_M, TerrainAt, above_sea_level_m
from .route import RoutePoint
from .settings import CameraMount, CameraSettings, FlightAllowance

STATIONS_EVERY_M = 100.0
CLEAR_OF_LAUNCH_M = 1.0
NO_OFFSET_BELOW_M = 1e-9


def principal_offset_m(agl_m: float, camera: CameraMount) -> float:
    """How far from under the aircraft the camera looks at the ground, in level flight."""
    return max(0.0, agl_m) / math.tan(math.radians(camera.tilt_down_from_horizontal_deg))


def view_side_m(agl_m: float, camera: CameraMount) -> float:
    """The ground the shorter side of the camera's frame spans, looking straight down from a
    height."""
    return 2.0 * max(0.0, agl_m) * math.tan(math.radians(camera.field_of_view_deg / 2.0))


def height_a_view_is_seen_from_m(view_m: float, camera: CameraMount) -> float:
    """The height from which the shorter side of the camera's frame spans this much ground."""
    return view_m / (2.0 * math.tan(math.radians(camera.field_of_view_deg / 2.0)))


def frame_reach_m(agl_m: float, camera: CameraSettings) -> float:
    """How far from the ground point the camera looks at its frame's corners see, taking the
    ground there as square to the camera's view."""
    mount = camera.mount
    slant_m = max(0.0, agl_m) / math.sin(math.radians(mount.tilt_down_from_horizontal_deg))
    corner_over_shorter_side = math.hypot(camera.width_px, camera.height_px) / min(
        camera.width_px, camera.height_px)
    return slant_m * math.tan(math.radians(mount.field_of_view_deg / 2.0)) * (
        corner_over_shorter_side)


def view_swing_across_track_m(agl_m: float, camera: CameraMount, largest_roll_deg: float) -> float:
    """How far across the track a roll of ``largest_roll_deg``, either way, swings the ground
    point the camera looks at from where level flight puts it."""
    down_angle = math.radians(camera.tilt_down_from_horizontal_deg)
    azimuth = math.radians(camera.tilt_azimuth_body_deg)
    boresight_right = math.cos(down_angle) * math.sin(azimuth)
    boresight_down = math.sin(down_angle)
    height_m = max(0.0, agl_m)
    level_across_track_m = height_m * boresight_right / boresight_down
    swing_m = 0.0
    for roll in (-math.radians(largest_roll_deg), math.radians(largest_roll_deg)):
        rolled_right = boresight_right * math.cos(roll) - boresight_down * math.sin(roll)
        rolled_down = boresight_right * math.sin(roll) + boresight_down * math.cos(roll)
        if rolled_down <= 0.0:
            raise ValueError(
                "the camera looks at or above the horizon when the aircraft rolls "
                f"{largest_roll_deg:g} degrees")
        swing_m = max(swing_m,
                      abs(height_m * rolled_right / rolled_down - level_across_track_m))
    return swing_m


@dataclass(frozen=True)
class GroundDisc:
    """A disc of mapped ground, and the height above it the plan sees it from: the planned
    height of the route there. Ground mapped for no one height, as every heading out of
    launch is, is seen from the highest the plan flies."""

    latitude_deg: float
    longitude_deg: float
    radius_m: float
    seen_from_agl_m: float = math.inf

    def holds(self, latitude_deg: float, longitude_deg: float) -> bool:
        return metres_between(
            self.latitude_deg, self.longitude_deg, latitude_deg, longitude_deg) <= self.radius_m


@dataclass(frozen=True)
class MappedGround:
    """The ground a world holds, as the discs that make it up: one around the camera's view
    centre at every station along the route, and one around launch for the climb-out, which
    may leave on any heading; and the greatest height above it the route is planned at."""

    discs: tuple[GroundDisc, ...]
    highest_agl_m: float = LOWEST_MAPPED_AGL_M

    @classmethod
    def of(cls, camera: CameraSettings, flight: FlightAllowance, route: Sequence[RoutePoint],
           terrain_at: TerrainAt) -> MappedGround:
        home_terrain_m = terrain_at(route[0].latitude_deg, route[0].longitude_deg)

        def planned_altitude_m(point: RoutePoint) -> float:
            return above_sea_level_m(point, home_terrain_m, terrain_at)

        def reach_m(planned_agl_m: float) -> float:
            highest_agl_m = planned_agl_m + flight.above_plan_m
            return (flight.off_route_m
                    + view_swing_across_track_m(
                        highest_agl_m, camera.mount, flight.largest_roll_deg)
                    + frame_reach_m(highest_agl_m, camera)
                    + principal_offset_m(highest_agl_m, camera.mount)
                    - principal_offset_m(planned_agl_m, camera.mount))

        discs: list[GroundDisc] = []
        highest_agl_m = LOWEST_MAPPED_AGL_M
        for start, end in itertools.pairwise(route):
            leg_m = metres_between(
                start.latitude_deg, start.longitude_deg, end.latitude_deg, end.longitude_deg)
            if leg_m < CLEAR_OF_LAUNCH_M:
                continue
            bearing = bearing_rad(
                start.latitude_deg, start.longitude_deg, end.latitude_deg, end.longitude_deg)
            steps = max(1, math.ceil(leg_m / STATIONS_EVERY_M))
            for step in range(steps + 1):
                along = step / steps
                latitude = start.latitude_deg + (end.latitude_deg - start.latitude_deg) * along
                longitude = start.longitude_deg + (end.longitude_deg - start.longitude_deg) * along
                altitude_m = (planned_altitude_m(start)
                              + (planned_altitude_m(end) - planned_altitude_m(start)) * along)
                agl_m = max(LOWEST_MAPPED_AGL_M, altitude_m - terrain_at(latitude, longitude))
                highest_agl_m = max(highest_agl_m, agl_m)
                discs.append(cls._around_the_view(
                    latitude, longitude, bearing, agl_m, camera.mount, reach_m(agl_m)))
        clear_of_launch = next(
            (point for point in route[1:] if metres_between(
                route[0].latitude_deg, route[0].longitude_deg,
                point.latitude_deg, point.longitude_deg) > CLEAR_OF_LAUNCH_M), None)
        if clear_of_launch is not None:
            cruise_agl_m = max(
                LOWEST_MAPPED_AGL_M, planned_altitude_m(clear_of_launch) - home_terrain_m)
            discs.append(GroundDisc(
                route[0].latitude_deg, route[0].longitude_deg,
                metres_between(route[0].latitude_deg, route[0].longitude_deg,
                               clear_of_launch.latitude_deg, clear_of_launch.longitude_deg)
                + reach_m(cruise_agl_m) + principal_offset_m(cruise_agl_m, camera.mount)))
        if not discs:
            raise ValueError("a route that goes nowhere maps no ground")
        return cls(tuple(discs), highest_agl_m)

    @staticmethod
    def _around_the_view(latitude_deg: float, longitude_deg: float, bearing: float, agl_m: float,
                         camera: CameraMount, radius_m: float) -> GroundDisc:
        offset_m = principal_offset_m(agl_m, camera)
        if offset_m <= NO_OFFSET_BELOW_M:
            return GroundDisc(latitude_deg, longitude_deg, radius_m, agl_m)
        view_latitude, view_longitude = moved(
            latitude_deg, longitude_deg,
            bearing + math.radians(camera.tilt_azimuth_body_deg), offset_m)
        return GroundDisc(view_latitude, view_longitude, radius_m, agl_m)

    def holds(self, latitude_deg: float, longitude_deg: float) -> bool:
        return any(disc.holds(latitude_deg, longitude_deg) for disc in self.discs)

    def seen_from_below(self, agl_m: float) -> MappedGround | None:
        """The ground the plan sees from below a height above it; None when it sees none."""
        low = tuple(disc for disc in self.discs if disc.seen_from_agl_m < agl_m)
        return MappedGround(low, agl_m) if low else None
