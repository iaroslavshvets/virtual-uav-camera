"""A route as it is planned to be flown: where the aircraft is along it, how high, heading
where."""
from __future__ import annotations

import math

import pytest

from virtual_uav_camera.places import METRES_PER_DEGREE
from virtual_uav_camera.planned_flight import LOWEST_MAPPED_AGL_M, PlannedFlight
from virtual_uav_camera.route import AltitudeFrame, RoutePoint

LATITUDE_DEG = 50.0
TERRAIN_M = 120.0
CRUISE_ABOVE_HOME_M = 400.0
EAST_LEG_M = 6_000.0
NORTH_LEG_M = 2_000.0


def _level_terrain(_latitude_deg: float, _longitude_deg: float) -> float:
    return TERRAIN_M


def _east_of(longitude_deg: float, metres: float) -> float:
    return longitude_deg + metres / (METRES_PER_DEGREE * math.cos(math.radians(LATITUDE_DEG)))


def _flight() -> PlannedFlight:
    """Launch, 6 km east while climbing to the cruise height, then 2 km north at it."""
    turn = _east_of(30.0, EAST_LEG_M)
    return PlannedFlight.of([
        RoutePoint(LATITUDE_DEG, 30.0, TERRAIN_M, AltitudeFrame.ABOVE_SEA_LEVEL),
        RoutePoint(LATITUDE_DEG, turn, CRUISE_ABOVE_HOME_M, AltitudeFrame.ABOVE_HOME),
        RoutePoint(LATITUDE_DEG + NORTH_LEG_M / METRES_PER_DEGREE, turn, CRUISE_ABOVE_HOME_M,
                   AltitudeFrame.ABOVE_HOME),
    ], _level_terrain)


def test_the_flight_is_as_long_as_its_legs() -> None:
    assert _flight().length_m == pytest.approx(EAST_LEG_M + NORTH_LEG_M, rel=1e-3)


def test_the_flight_starts_at_launch_no_lower_than_the_ground_is_mapped_for() -> None:
    pose = _flight().pose_at(0.0)

    assert (pose.latitude_deg, pose.longitude_deg) == (LATITUDE_DEG, 30.0)
    assert pose.agl_m == LOWEST_MAPPED_AGL_M
    assert pose.yaw_deg == pytest.approx(90.0, abs=0.01)


def test_half_way_up_the_climb_the_aircraft_is_half_way_to_its_cruise_height() -> None:
    pose = _flight().pose_at(0.5 * EAST_LEG_M / (EAST_LEG_M + NORTH_LEG_M))

    assert pose.longitude_deg == pytest.approx(_east_of(30.0, EAST_LEG_M / 2.0), abs=1e-6)
    assert pose.agl_m == pytest.approx(CRUISE_ABOVE_HOME_M / 2.0, rel=1e-3)
    assert (pose.roll_deg, pose.pitch_deg) == (0.0, 0.0)


def test_past_the_turn_the_aircraft_heads_along_the_next_leg() -> None:
    pose = _flight().pose_at(0.9)

    assert pose.yaw_deg == pytest.approx(0.0, abs=0.01)
    assert pose.agl_m == pytest.approx(CRUISE_ABOVE_HOME_M, rel=1e-3)


def test_the_flight_ends_at_the_route_s_last_place() -> None:
    flight = _flight()
    last = flight.track()[-1]

    for share in (1.0, 1.7):
        pose = flight.pose_at(share)
        assert (pose.latitude_deg, pose.longitude_deg) == pytest.approx(last)


def test_the_track_is_every_place_the_route_turns_at() -> None:
    assert len(_flight().track()) == 3
