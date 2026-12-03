"""The ground a world holds: wherever the camera can look from where the aircraft may fly,
off its route and above its planned height as far as it is allowed, rolled as far as it rolls."""
from __future__ import annotations

import math

import pytest

from virtual_uav_camera.mapped_ground import (
    MappedGround,
    frame_reach_m,
    height_a_view_is_seen_from_m,
    principal_offset_m,
    view_side_m,
    view_swing_across_track_m,
)
from virtual_uav_camera.route import AltitudeFrame, RoutePoint
from virtual_uav_camera.settings import CameraMount, CameraSettings, FlightAllowance

METRES_PER_DEGREE = math.pi * 6_371_008.8 / 180.0
OFF_ROUTE_M = 250.0
LARGEST_ROLL_DEG = 30.0
ABOVE_PLAN_M = 50.0
FLIGHT = FlightAllowance(off_route_m=OFF_ROUTE_M, largest_roll_deg=LARGEST_ROLL_DEG,
                         above_plan_m=ABOVE_PLAN_M)
FRAME_SIZE_PX = (640, 480)
HEIGHT_ABOVE_GROUND_M = 500.0
TERRAIN_M = 120.0
ROUTE_LATITUDE_DEG = 50.0
NADIR = CameraMount(field_of_view_deg=80.0, tilt_down_from_horizontal_deg=90.0,
                    tilt_azimuth_body_deg=0.0, roll_about_boresight_deg=0.0)
TILTED_AHEAD = CameraMount(field_of_view_deg=58.0, tilt_down_from_horizontal_deg=45.0,
                           tilt_azimuth_body_deg=0.0, roll_about_boresight_deg=0.0)
TILTED_TO_THE_SIDE = CameraMount(field_of_view_deg=58.0, tilt_down_from_horizontal_deg=45.0,
                                 tilt_azimuth_body_deg=90.0, roll_about_boresight_deg=0.0)
JUST_INSIDE = 0.98
JUST_OUTSIDE = 1.05


def _level_terrain(_latitude_deg: float, _longitude_deg: float) -> float:
    return TERRAIN_M


def _camera(mount: CameraMount = NADIR) -> CameraSettings:
    return CameraSettings(mount, *FRAME_SIZE_PX)


def _east_of(longitude_deg: float, metres: float) -> float:
    return longitude_deg + metres / (
        METRES_PER_DEGREE * math.cos(math.radians(ROUTE_LATITUDE_DEG)))


def _north_of(latitude_deg: float, metres: float) -> float:
    return latitude_deg + metres / METRES_PER_DEGREE


def _eastbound_route(length_m: float = 20_000.0) -> list[RoutePoint]:
    """Launch, a first waypoint 300 m on, then a long leg east, all at one height."""
    return [
        RoutePoint(ROUTE_LATITUDE_DEG, 30.0, TERRAIN_M, AltitudeFrame.ABOVE_SEA_LEVEL),
        RoutePoint(ROUTE_LATITUDE_DEG, _east_of(30.0, 300.0), HEIGHT_ABOVE_GROUND_M,
                   AltitudeFrame.ABOVE_HOME),
        RoutePoint(ROUTE_LATITUDE_DEG, _east_of(30.0, length_m), HEIGHT_ABOVE_GROUND_M,
                   AltitudeFrame.ABOVE_HOME),
    ]


def _mapped(mount: CameraMount = NADIR) -> MappedGround:
    return MappedGround.of(_camera(mount), FLIGHT, _eastbound_route(), _level_terrain)


def _reach_across_the_track_m(mount: CameraMount = NADIR,
                              agl_m: float = HEIGHT_ABOVE_GROUND_M,
                              above_plan_m: float = ABOVE_PLAN_M) -> float:
    highest_m = agl_m + above_plan_m
    return (OFF_ROUTE_M + view_swing_across_track_m(highest_m, mount, LARGEST_ROLL_DEG)
            + frame_reach_m(highest_m, _camera(mount)))


def test_a_roll_swings_a_nadir_view_by_the_height_times_its_tangent() -> None:
    assert view_swing_across_track_m(HEIGHT_ABOVE_GROUND_M, NADIR, LARGEST_ROLL_DEG) == (
        pytest.approx(HEIGHT_ABOVE_GROUND_M * math.tan(math.radians(LARGEST_ROLL_DEG))))


def test_a_camera_tilted_ahead_swings_as_far_and_one_tilted_to_the_side_farther() -> None:
    nadir = view_swing_across_track_m(HEIGHT_ABOVE_GROUND_M, NADIR, LARGEST_ROLL_DEG)

    assert view_swing_across_track_m(
        HEIGHT_ABOVE_GROUND_M, TILTED_AHEAD, LARGEST_ROLL_DEG) == pytest.approx(nadir)
    assert view_swing_across_track_m(
        HEIGHT_ABOVE_GROUND_M, TILTED_TO_THE_SIDE, LARGEST_ROLL_DEG) > nadir


def test_a_mount_the_largest_roll_lifts_to_the_horizon_is_refused() -> None:
    shallow_to_the_side = CameraMount(
        field_of_view_deg=58.0, tilt_down_from_horizontal_deg=20.0, tilt_azimuth_body_deg=90.0,
        roll_about_boresight_deg=0.0)

    with pytest.raises(ValueError, match="horizon"):
        view_swing_across_track_m(HEIGHT_ABOVE_GROUND_M, shallow_to_the_side, LARGEST_ROLL_DEG)


def test_a_nadir_frame_reaches_from_its_centre_to_its_corners() -> None:
    half_diagonal_px = math.hypot(*FRAME_SIZE_PX) / 2.0
    metres_a_pixel = view_side_m(HEIGHT_ABOVE_GROUND_M, NADIR) / min(FRAME_SIZE_PX)

    assert frame_reach_m(HEIGHT_ABOVE_GROUND_M, _camera()) == pytest.approx(
        half_diagonal_px * metres_a_pixel)


def test_a_tilted_frame_reaches_as_far_as_its_slant_to_the_ground_puts_it() -> None:
    straight_down = CameraMount(field_of_view_deg=TILTED_AHEAD.field_of_view_deg)
    slant_m = HEIGHT_ABOVE_GROUND_M / math.sin(math.radians(45.0))

    assert frame_reach_m(HEIGHT_ABOVE_GROUND_M, _camera(TILTED_AHEAD)) == pytest.approx(
        slant_m * math.tan(math.radians(29.0)) * math.hypot(*FRAME_SIZE_PX)
        / min(FRAME_SIZE_PX))
    assert frame_reach_m(HEIGHT_ABOVE_GROUND_M, _camera(TILTED_AHEAD)) > frame_reach_m(
        HEIGHT_ABOVE_GROUND_M, _camera(straight_down))


def test_a_tilted_camera_looks_at_ground_ahead_of_the_aircraft() -> None:
    assert principal_offset_m(HEIGHT_ABOVE_GROUND_M, NADIR) == pytest.approx(0.0, abs=1e-9)
    assert principal_offset_m(HEIGHT_ABOVE_GROUND_M, TILTED_AHEAD) == pytest.approx(
        HEIGHT_ABOVE_GROUND_M)


@pytest.mark.parametrize("side", [-1.0, 1.0])
def test_the_ground_a_rolled_camera_looks_at_from_the_corridor_s_edge_is_mapped(
        side: float) -> None:
    mid_route_deg = _east_of(30.0, 10_000.0)
    reach_m = _reach_across_the_track_m()

    assert _mapped().holds(
        _north_of(ROUTE_LATITUDE_DEG, side * reach_m * JUST_INSIDE), mid_route_deg)
    assert not _mapped().holds(
        _north_of(ROUTE_LATITUDE_DEG, side * reach_m * JUST_OUTSIDE), mid_route_deg)


def test_the_ground_the_camera_sees_from_above_its_planned_height_is_mapped() -> None:
    held_to_its_plan = MappedGround.of(
        _camera(), FlightAllowance(off_route_m=OFF_ROUTE_M, largest_roll_deg=LARGEST_ROLL_DEG,
                                   above_plan_m=0.0),
        _eastbound_route(), _level_terrain)
    mid_route_deg = _east_of(30.0, 10_000.0)
    seen_from_above_the_plan_m = _reach_across_the_track_m() * JUST_INSIDE

    assert seen_from_above_the_plan_m > _reach_across_the_track_m(above_plan_m=0.0)
    assert _mapped().holds(
        _north_of(ROUTE_LATITUDE_DEG, seen_from_above_the_plan_m), mid_route_deg)
    assert not held_to_its_plan.holds(
        _north_of(ROUTE_LATITUDE_DEG, seen_from_above_the_plan_m), mid_route_deg)


def test_a_tilted_camera_above_its_planned_height_looks_at_ground_farther_ahead() -> None:
    farther_ahead_m = (principal_offset_m(HEIGHT_ABOVE_GROUND_M + ABOVE_PLAN_M, TILTED_AHEAD)
                       - principal_offset_m(HEIGHT_ABOVE_GROUND_M, TILTED_AHEAD))
    looks_ahead_m = principal_offset_m(HEIGHT_ABOVE_GROUND_M, TILTED_AHEAD)
    reach_m = _reach_across_the_track_m(TILTED_AHEAD)
    route_end_deg = _east_of(30.0, 20_000.0)

    assert farther_ahead_m == pytest.approx(ABOVE_PLAN_M)
    assert _mapped(TILTED_AHEAD).holds(
        ROUTE_LATITUDE_DEG,
        _east_of(route_end_deg, looks_ahead_m + (farther_ahead_m + reach_m) * JUST_INSIDE))
    assert not _mapped(TILTED_AHEAD).holds(
        ROUTE_LATITUDE_DEG,
        _east_of(route_end_deg, looks_ahead_m + (farther_ahead_m + reach_m) * JUST_OUTSIDE))


def test_a_tilted_camera_s_ground_is_mapped_past_the_route_s_end_and_not_behind_it() -> None:
    mapped = _mapped(TILTED_AHEAD)
    looks_ahead_m = principal_offset_m(HEIGHT_ABOVE_GROUND_M, TILTED_AHEAD)
    reach_m = _reach_across_the_track_m(TILTED_AHEAD)
    route_end_deg = _east_of(30.0, 20_000.0)

    assert mapped.holds(
        ROUTE_LATITUDE_DEG, _east_of(route_end_deg, (looks_ahead_m + reach_m) * JUST_INSIDE))
    assert not _mapped(NADIR).holds(
        ROUTE_LATITUDE_DEG, _east_of(route_end_deg, (looks_ahead_m + reach_m) * JUST_INSIDE))


@pytest.mark.parametrize("bearing_deg", [90.0, 180.0, 225.0, 270.0])
def test_every_heading_out_of_launch_is_mapped_as_far_as_the_first_waypoint_is(
        bearing_deg: float) -> None:
    first_waypoint_m = 300.0
    reach_m = first_waypoint_m + _reach_across_the_track_m()
    away_m = reach_m * JUST_INSIDE

    assert _mapped().holds(
        _north_of(ROUTE_LATITUDE_DEG, away_m * math.cos(math.radians(bearing_deg))),
        _east_of(30.0, away_m * math.sin(math.radians(bearing_deg))))


def test_ground_under_low_flight_is_mapped_as_for_the_lowest_height_the_map_is_planned_for(
        ) -> None:
    low_route = [
        RoutePoint(ROUTE_LATITUDE_DEG, 30.0, TERRAIN_M, AltitudeFrame.ABOVE_SEA_LEVEL),
        RoutePoint(ROUTE_LATITUDE_DEG, _east_of(30.0, 5_000.0), 5.0, AltitudeFrame.ABOVE_TERRAIN),
    ]
    mapped = MappedGround.of(_camera(), FLIGHT, low_route, _level_terrain)
    reach_m = _reach_across_the_track_m(agl_m=30.0)

    assert mapped.holds(_north_of(ROUTE_LATITUDE_DEG, reach_m * JUST_INSIDE), _east_of(30.0, 4_000.0))


def _climbing_route() -> list[RoutePoint]:
    """Launch, then a climb of 3 km to 600 m above home, then a leg east at that height."""
    return [
        RoutePoint(ROUTE_LATITUDE_DEG, 30.0, TERRAIN_M, AltitudeFrame.ABOVE_SEA_LEVEL),
        RoutePoint(ROUTE_LATITUDE_DEG, _east_of(30.0, 3_000.0), 600.0, AltitudeFrame.ABOVE_HOME),
        RoutePoint(ROUTE_LATITUDE_DEG, _east_of(30.0, 9_000.0), 600.0, AltitudeFrame.ABOVE_HOME),
    ]


def test_the_ground_the_plan_sees_from_below_a_height_is_the_ground_under_that_stretch() -> None:
    mapped = MappedGround.of(_camera(), FLIGHT, _climbing_route(), _level_terrain)

    low = mapped.seen_from_below(200.0)

    assert low is not None
    assert low.holds(ROUTE_LATITUDE_DEG, 30.0), "launch is seen from the ground up"
    assert low.holds(ROUTE_LATITUDE_DEG, _east_of(30.0, 900.0)), "180 m up the climb"
    assert not low.holds(ROUTE_LATITUDE_DEG, _east_of(30.0, 2_400.0)), "480 m up the climb"
    assert not low.holds(ROUTE_LATITUDE_DEG, _east_of(30.0, 8_000.0)), "the cruise"
    assert low.highest_agl_m == pytest.approx(200.0)


def test_no_ground_is_seen_from_below_the_lowest_height_the_plan_flies() -> None:
    mapped = MappedGround.of(_camera(), FLIGHT, _eastbound_route(), _level_terrain)

    assert mapped.seen_from_below(20.0) is None


def test_every_heading_out_of_launch_is_seen_from_no_lower_than_the_cruise() -> None:
    mapped = MappedGround.of(_camera(), FLIGHT, _climbing_route(), _level_terrain)

    low = mapped.seen_from_below(200.0)

    assert low is not None
    assert mapped.holds(ROUTE_LATITUDE_DEG, _east_of(30.0, -2_000.0))
    assert not low.holds(ROUTE_LATITUDE_DEG, _east_of(30.0, -2_000.0))


def test_a_camera_s_view_is_as_wide_as_its_field_of_view_spans_from_its_height() -> None:
    assert view_side_m(400.0, NADIR) == pytest.approx(2.0 * 400.0 * math.tan(math.radians(40.0)))
    assert height_a_view_is_seen_from_m(view_side_m(400.0, NADIR), NADIR) == pytest.approx(400.0)
