"""The route a waypoints file flies."""
from __future__ import annotations

import pytest

from virtual_uav_camera.route import AltitudeFrame, RoutePoint, route_of

HOME = "0\t1\t0\t16\t0\t0\t0\t0\t50.74267606\t30.20035420\t127.1\t1"
TAKEOFF_WITHOUT_A_POSITION = "1\t0\t3\t22\t0\t0\t0\t0\t0.0\t0.0\t300.0\t1"
ABOVE_HOME = "2\t0\t3\t16\t0\t0\t0\t0\t50.75047108\t30.19817834\t107.0\t1"
ABOVE_TERRAIN = "3\t0\t10\t16\t0\t0\t0\t0\t50.76\t30.21\t250.0\t1"
ABOVE_SEA_LEVEL = "4\t0\t0\t16\t0\t0\t0\t0\t50.77\t30.22\t480.0\t1"
JUMP_BACK_TO_ITEM_2 = "5\t0\t3\t177\t2\t3\t0\t0\t0.0\t0.0\t0.0\t1"


def _waypoints(*rows: str) -> str:
    return "\n".join(["QGC WPL 110", *rows]) + "\n"


def test_the_route_is_the_positions_the_waypoints_file_names_in_order() -> None:
    route = route_of(_waypoints(
        HOME, TAKEOFF_WITHOUT_A_POSITION, ABOVE_HOME, ABOVE_TERRAIN, ABOVE_SEA_LEVEL))

    assert route == [
        RoutePoint(50.74267606, 30.20035420, 127.1, AltitudeFrame.ABOVE_SEA_LEVEL),
        RoutePoint(50.75047108, 30.19817834, 107.0, AltitudeFrame.ABOVE_HOME),
        RoutePoint(50.76, 30.21, 250.0, AltitudeFrame.ABOVE_TERRAIN),
        RoutePoint(50.77, 30.22, 480.0, AltitudeFrame.ABOVE_SEA_LEVEL),
    ]


def test_the_first_position_is_home_above_sea_level_whatever_frame_its_row_names() -> None:
    home_in_another_frame = HOME.replace("0\t1\t0\t16", "0\t1\t3\t16")

    assert route_of(_waypoints(home_in_another_frame, ABOVE_HOME))[0].frame is (
        AltitudeFrame.ABOVE_SEA_LEVEL)


def test_a_jump_back_adds_the_leg_that_closes_its_loop_once() -> None:
    route = route_of(_waypoints(
        HOME, TAKEOFF_WITHOUT_A_POSITION, ABOVE_HOME, ABOVE_TERRAIN, ABOVE_SEA_LEVEL,
        JUMP_BACK_TO_ITEM_2))

    assert [(point.latitude_deg, point.longitude_deg) for point in route] == [
        (50.74267606, 30.20035420), (50.75047108, 30.19817834), (50.76, 30.21), (50.77, 30.22),
        (50.75047108, 30.19817834), (50.76, 30.21), (50.77, 30.22)]


@pytest.mark.parametrize("text", ["", "not a waypoints file\n", "QGC WPL 110\n"])
def test_a_file_that_names_no_route_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        route_of(text)
