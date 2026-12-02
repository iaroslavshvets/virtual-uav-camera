"""Poses read over MAVLink: the true pose a simulated aircraft's flight controller reports
of itself in SIM_STATE, taken above the camera world's ground."""
from __future__ import annotations

import contextlib
import math
import socket
import threading
import time
from collections.abc import Sequence
from typing import Any

import pytest

from virtual_uav_camera.mavlink_poses import (
    CAMERA_HEIGHT_ON_THE_GROUND_M,
    SIM_STATE_ID,
    PosesOverMavlink,
)

from .a_pretend_autopilot import PretendAutopilot

LATITUDE_DEG, LONGITUDE_DEG = 50.78, 30.12
FARTHER_NORTH_DEG = 50.79
DEGREES_E7 = 10_000_000
GROUND_MSL_M = 120.0
AGL_M = 245.0
POSES_A_SECOND = 25.0
MICROSECONDS_A_SECOND = 1_000_000
A_POSE_IS_WAITED_FOR_S = 1.0
THE_LINK_IS_READ_DRY_WITHIN_S = 2.0
THE_AUTOPILOT, A_GROUND_STATION = 1, 190
SET_MESSAGE_INTERVAL = 511
THIS_MACHINE = "127.0.0.1"
ARRIVES_WITHIN_S = 5.0
SAID_EVERY_S = 0.05


class _Message:
    """One decoded message, as pymavlink hands it over."""

    def __init__(self, kind: str, component: int = THE_AUTOPILOT, **fields: float) -> None:
        self._kind = kind
        self._component = component
        self._fields = fields

    def get_type(self) -> str:
        return self._kind

    def to_dict(self) -> dict[str, float]:
        return dict(self._fields)

    def get_srcSystem(self) -> int:
        return 1

    def get_srcComponent(self) -> int:
        return self._component


def _heartbeat(component: int = THE_AUTOPILOT) -> _Message:
    return _Message("HEARTBEAT", component)


def _simulator_state(latitude_deg: float = LATITUDE_DEG,
                     altitude_msl_m: float = GROUND_MSL_M + AGL_M) -> _Message:
    return _Message(
        "SIM_STATE", lat_int=round(latitude_deg * DEGREES_E7),
        lon_int=round(LONGITUDE_DEG * DEGREES_E7), alt=altitude_msl_m,
        roll=math.radians(2.0), pitch=math.radians(-3.0), yaw=math.radians(-90.0))


class _CommandsSent:
    def __init__(self) -> None:
        self.message_intervals_us: list[tuple[int, float]] = []

    def command_long_send(
        self, target_system: int, target_component: int, command: int,
        confirmation: int, param1: float, param2: float, param3: float,
        param4: float, param5: float, param6: float, param7: float,
    ) -> None:
        assert command == SET_MESSAGE_INTERVAL
        self.message_intervals_us.append((round(param1), param2))


class _LinkWithWhatWasSent:
    """A link whose messages were all sent already: they sit in the socket and nothing more
    arrives; a blocking read waits out its timeout, as pymavlink's does."""

    def __init__(self, *messages: _Message) -> None:
        self.queued = list(messages)
        self.mav = _CommandsSent()
        self.closed = False
        self.read_dry = threading.Event()

    def recv_match(self, *, type: Sequence[str] | None = None, blocking: bool = False,
                   timeout: float | None = None) -> _Message | None:
        if self.queued:
            return self.queued.pop(0)
        self.read_dry.set()
        if blocking and timeout is not None:
            time.sleep(timeout)
        return None

    def close(self) -> None:
        self.closed = True


def _level_ground(_latitude_deg: float, _longitude_deg: float) -> float:
    return GROUND_MSL_M


def _poses(link: _LinkWithWhatWasSent, **options: Any) -> PosesOverMavlink:
    return PosesOverMavlink(link, _level_ground, poses_a_second=POSES_A_SECOND, **options)


def test_a_sim_state_is_a_pose_in_degrees_above_the_world_s_ground() -> None:
    poses = _poses(_LinkWithWhatWasSent(_simulator_state()))
    try:
        arrived = poses.newest_pose(A_POSE_IS_WAITED_FOR_S)
    finally:
        poses.close()

    assert arrived is not None
    pose = arrived.pose
    assert (pose.latitude_deg, pose.longitude_deg) == pytest.approx((LATITUDE_DEG, LONGITUDE_DEG))
    assert pose.agl_m == pytest.approx(AGL_M)
    assert (pose.yaw_deg, pose.roll_deg, pose.pitch_deg) == pytest.approx((270.0, 2.0, -3.0))


def test_the_autopilot_is_asked_once_for_its_true_pose_as_often_as_the_camera_exposes() -> None:
    link = _LinkWithWhatWasSent(_heartbeat(A_GROUND_STATION), _heartbeat(), _heartbeat())
    poses = _poses(link)
    try:
        assert link.read_dry.wait(THE_LINK_IS_READ_DRY_WITHIN_S)
    finally:
        poses.close()

    assert link.mav.message_intervals_us == [
        (SIM_STATE_ID, round(MICROSECONDS_A_SECOND / POSES_A_SECOND))]


def test_a_backlog_is_one_pose_the_newest_stamped_when_the_reader_got_to_it() -> None:
    clock = [10.0]

    def now() -> float:
        clock[0] += 1.0
        return clock[0]

    link = _LinkWithWhatWasSent(
        _simulator_state(), _simulator_state(50.785), _simulator_state(FARTHER_NORTH_DEG))
    poses = _poses(link, now_fn=now)
    try:
        assert link.read_dry.wait(THE_LINK_IS_READ_DRY_WITHIN_S)
        arrived = poses.newest_pose(A_POSE_IS_WAITED_FOR_S)
        nothing_more = poses.newest_pose(0.0)
    finally:
        poses.close()

    assert arrived is not None and nothing_more is None
    assert arrived.pose.latitude_deg == pytest.approx(FARTHER_NORTH_DEG)
    assert arrived.arrived_s == 11.0


def test_a_pose_keeps_the_moment_it_arrived_however_late_it_is_taken() -> None:
    clock = [10.0]
    link = _LinkWithWhatWasSent(_simulator_state())
    poses = _poses(link, now_fn=lambda: clock[0])
    try:
        assert link.read_dry.wait(THE_LINK_IS_READ_DRY_WITHIN_S)
        clock[0] += 0.09
        arrived = poses.newest_pose(A_POSE_IS_WAITED_FOR_S)
    finally:
        poses.close()

    assert arrived is not None and arrived.arrived_s == 10.0


def test_only_the_simulator_s_truth_is_a_pose_never_the_autopilot_s_estimate() -> None:
    estimate = _Message("GLOBAL_POSITION_INT", lat=0, lon=0, alt=0)
    poses = _poses(_LinkWithWhatWasSent(estimate, _Message("VFR_HUD", alt=5.0)))
    try:
        assert poses.newest_pose(A_POSE_IS_WAITED_FOR_S) is None
    finally:
        poses.close()


def test_an_aircraft_standing_on_the_ground_is_seen_from_its_camera_s_height() -> None:
    poses = _poses(_LinkWithWhatWasSent(_simulator_state(altitude_msl_m=GROUND_MSL_M - 0.4)))
    try:
        arrived = poses.newest_pose(A_POSE_IS_WAITED_FOR_S)
    finally:
        poses.close()

    assert arrived is not None and arrived.pose.agl_m == CAMERA_HEIGHT_ON_THE_GROUND_M


def test_a_pose_over_ground_the_world_has_no_terrain_for_is_passed_over() -> None:
    poses = PosesOverMavlink(
        _LinkWithWhatWasSent(_simulator_state()), lambda _latitude, _longitude: math.nan,
        poses_a_second=POSES_A_SECOND)
    try:
        assert poses.newest_pose(A_POSE_IS_WAITED_FOR_S) is None
    finally:
        poses.close()


def test_closing_the_poses_closes_the_link() -> None:
    link = _LinkWithWhatWasSent()
    poses = _poses(link)

    poses.close()

    assert link.closed
    assert poses.newest_pose(A_POSE_IS_WAITED_FOR_S) is None


def test_a_sim_state_of_mavlink_1_says_its_place_in_degrees() -> None:
    without_the_finer_place = _Message(
        "SIM_STATE", lat=LATITUDE_DEG, lon=LONGITUDE_DEG, alt=GROUND_MSL_M + AGL_M,
        roll=0.0, pitch=0.0, yaw=0.0)
    poses = _poses(_LinkWithWhatWasSent(without_the_finer_place))
    try:
        arrived = poses.newest_pose(A_POSE_IS_WAITED_FOR_S)
    finally:
        poses.close()

    assert arrived is not None
    assert (arrived.pose.latitude_deg, arrived.pose.longitude_deg) == (LATITUDE_DEG, LONGITUDE_DEG)


def _a_free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as found:
        found.bind((THIS_MACHINE, 0))
        return int(found.getsockname()[1])


def test_poses_are_read_off_a_real_mavlink_connection() -> None:
    port = _a_free_udp_port()
    poses = PosesOverMavlink.connect(
        f"udpin:{THIS_MACHINE}:{port}", _level_ground, poses_a_second=POSES_A_SECOND)
    autopilot = PretendAutopilot()
    asked_for: list[tuple[int, float]] = []
    arrived = None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sitl:
        sitl.settimeout(SAID_EVERY_S)
        waited_until = time.monotonic() + ARRIVES_WITHIN_S
        try:
            while (arrived is None or not asked_for) and time.monotonic() < waited_until:
                sitl.sendto(autopilot.heartbeat(), (THIS_MACHINE, port))
                sitl.sendto(autopilot.true_pose(
                    LATITUDE_DEG, LONGITUDE_DEG, GROUND_MSL_M + AGL_M, yaw_deg=-90.0,
                    roll_deg=2.0, pitch_deg=-3.0), (THIS_MACHINE, port))
                arrived = poses.newest_pose(SAID_EVERY_S) or arrived
                with contextlib.suppress(TimeoutError):
                    asked_for += autopilot.message_intervals_asked_for(sitl.recv(4096))
        finally:
            poses.close()

    assert arrived is not None
    assert (arrived.pose.latitude_deg, arrived.pose.agl_m, arrived.pose.yaw_deg) == pytest.approx(
        (LATITUDE_DEG, AGL_M, 270.0), abs=1e-3)
    assert asked_for[0] == (SIM_STATE_ID, round(MICROSECONDS_A_SECOND / POSES_A_SECOND))
