"""Poses said in lines of text: one JSON object a line, from standard input or in UDP
datagrams, which is how anything that flies an aircraft tells the live camera where it is."""
from __future__ import annotations

import json
import socket
from collections.abc import Iterator

import pytest

from virtual_uav_camera.live_camera import ArrivedPose
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.pose_lines import PosesSaidInLines, lines_of_datagrams, pose_said_in

A_POSE = Pose(50.78, 30.12, 245.0, 92.0, 2.0, -3.0)
A_LINE = {"latitude_deg": 50.78, "longitude_deg": 30.12, "agl_m": 245.0, "yaw_deg": 92.0,
          "roll_deg": 2.0, "pitch_deg": -3.0}
GROUND_MSL_M = 120.0
ARRIVED_AT_S = 1000.0
SAID_AT_S = 12.5
A_POSE_IS_WAITED_FOR_S = 2.0
THIS_MACHINE = "127.0.0.1"
ANY_FREE_PORT = 0


def _level_ground(_latitude_deg: float, _longitude_deg: float) -> float:
    return GROUND_MSL_M


def _line(**changed: object) -> str:
    return json.dumps({**A_LINE, **changed})


def _without(*names: str) -> dict[str, object]:
    return {name: value for name, value in A_LINE.items() if name not in names}


def test_a_line_says_a_place_a_height_above_ground_and_an_attitude() -> None:
    said = pose_said_in(_line(), _level_ground)

    assert (said.pose, said.said_at_s) == (A_POSE, None)


def test_a_line_may_say_when_its_pose_was_true() -> None:
    assert pose_said_in(_line(t=SAID_AT_S), _level_ground).said_at_s == SAID_AT_S


def test_a_height_above_sea_level_is_taken_above_the_world_s_ground() -> None:
    line = json.dumps({**_without("agl_m"), "altitude_msl_m": GROUND_MSL_M + 245.0})

    assert pose_said_in(line, _level_ground).pose == A_POSE


def test_a_roll_and_a_pitch_left_out_are_level_flight() -> None:
    assert pose_said_in(json.dumps(_without("roll_deg", "pitch_deg")), _level_ground).pose == Pose(
        A_POSE.latitude_deg, A_POSE.longitude_deg, A_POSE.agl_m, A_POSE.yaw_deg)


@pytest.mark.parametrize(("line", "why"), [
    ("not json", "JSON"),
    (json.dumps([1, 2, 3]), "JSON"),
    (json.dumps(_without("latitude_deg")), "latitude_deg"),
    (json.dumps(_without("yaw_deg")), "yaw_deg"),
    (json.dumps(_without("agl_m")), "height"),
    (_line(altitude_msl_m=400.0), "height"),
    (_line(agl_m="high"), "agl_m"),
    (_line(roll_deg=float("nan")), "roll_deg"),
    (_line(t="now"), "t is"),
])
def test_a_line_that_says_no_pose_is_refused_with_what_is_wrong(line: str, why: str) -> None:
    with pytest.raises(ValueError, match=why):
        pose_said_in(line, _level_ground)


def test_a_height_above_sea_level_needs_a_world_with_terrain() -> None:
    with pytest.raises(ValueError, match="terrain"):
        pose_said_in(json.dumps({**_without("agl_m"), "altitude_msl_m": 400.0}), None)


def test_a_height_above_sea_level_needs_terrain_under_the_place_it_is_said_for() -> None:
    def no_terrain_here(_latitude_deg: float, _longitude_deg: float) -> float:
        return float("nan")

    with pytest.raises(ValueError, match="terrain under"):
        pose_said_in(json.dumps({**_without("agl_m"), "altitude_msl_m": 400.0}), no_terrain_here)


def test_each_pose_arrives_when_its_line_says_or_when_the_line_was_read() -> None:
    lines = iter([_line(t=SAID_AT_S)])
    poses = PosesSaidInLines(lines, _level_ground, now_fn=lambda: ARRIVED_AT_S)
    assert poses.newest_pose(A_POSE_IS_WAITED_FOR_S) == ArrivedPose(A_POSE, SAID_AT_S)
    poses.close()

    poses = PosesSaidInLines(iter([_line()]), _level_ground, now_fn=lambda: ARRIVED_AT_S)
    assert poses.newest_pose(A_POSE_IS_WAITED_FOR_S) == ArrivedPose(A_POSE, ARRIVED_AT_S)
    poses.close()


def test_a_line_that_says_no_pose_is_passed_over_and_said_once() -> None:
    not_read: list[str] = []
    released = _Gate()

    def lines() -> Iterator[str]:
        yield "not json"
        yield "not json"
        yield _line()
        released.wait()

    poses = PosesSaidInLines(lines(), _level_ground, now_fn=lambda: ARRIVED_AT_S,
                             said=not_read.append)

    assert poses.newest_pose(A_POSE_IS_WAITED_FOR_S) == ArrivedPose(A_POSE, ARRIVED_AT_S)
    released.open()
    poses.close()
    assert len(not_read) == 1 and "JSON" in not_read[0]


def test_poses_are_said_in_udp_datagrams_a_line_or_more_each() -> None:
    listening = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    listening.bind((THIS_MACHINE, ANY_FREE_PORT))
    poses = PosesSaidInLines(
        lines_of_datagrams(listening), _level_ground, now_fn=lambda: ARRIVED_AT_S,
        closes=listening.close)
    farther_on = _line(longitude_deg=30.13)

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as saying:
        saying.sendto(f"{_line()}\n{farther_on}\n".encode(), listening.getsockname())
        newest = poses.newest_pose(A_POSE_IS_WAITED_FOR_S)
    poses.close()

    assert newest is not None and newest.pose.longitude_deg == 30.13
    assert poses.newest_pose(A_POSE_IS_WAITED_FOR_S) is None


class _Gate:
    def __init__(self) -> None:
        import threading

        self._opened = threading.Event()

    def wait(self) -> None:
        self._opened.wait(A_POSE_IS_WAITED_FOR_S)

    def open(self) -> None:
        self._opened.set()
