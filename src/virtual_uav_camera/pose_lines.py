"""Poses said in lines of text: one JSON object a line, read from standard input or from UDP
datagrams. It is how anything that flies an aircraft tells the live camera where it is,
whatever it is written in.

A line says ``latitude_deg``, ``longitude_deg`` and ``yaw_deg``, and the aircraft's height as
``agl_m`` above the ground or as ``altitude_msl_m`` above sea level, which is taken above the
camera world's terrain. ``roll_deg`` and ``pitch_deg`` are level flight when left out. ``t``,
when it is there, is the moment the pose was true on the sayer's clock, in seconds; a line
without it is stamped when it was read.
"""
from __future__ import annotations

import json
import math
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import cast

from .live_camera import ArrivedPose, NewestPose
from .pose import Pose
from .terrain_tiles import TerrainMslAt

HEIGHT_ABOVE_GROUND = "agl_m"
HEIGHT_ABOVE_SEA_LEVEL = "altitude_msl_m"
SAID_AT = "t"
LEVEL_FLIGHT_DEG = 0.0
LARGEST_DATAGRAM_BYTES = 65_535
# How long a wait for a datagram lasts before it is looked at whether the socket was closed.
DATAGRAM_WAITED_FOR_S = 0.2


@dataclass(frozen=True)
class SaidPose:
    """A pose a line said, and when it was true if the line said that too."""

    pose: Pose
    said_at_s: float | None


def pose_said_in(line: str, ground_msl_at: TerrainMslAt | None) -> SaidPose:
    """The pose one line says. ``ground_msl_at`` is the camera world's terrain, which a height
    above sea level is taken above; a world without terrain has none."""
    try:
        said = json.loads(line)
    except ValueError as not_json:
        raise ValueError("a pose is said as one JSON object a line") from not_json
    if not isinstance(said, dict):
        raise ValueError("a pose is said as one JSON object a line")
    told = cast(dict[str, object], said)
    latitude_deg = _number(told, "latitude_deg")
    longitude_deg = _number(told, "longitude_deg")
    if (HEIGHT_ABOVE_GROUND in told) == (HEIGHT_ABOVE_SEA_LEVEL in told):
        raise ValueError(
            f"a pose says one height: {HEIGHT_ABOVE_GROUND} or {HEIGHT_ABOVE_SEA_LEVEL}")
    if HEIGHT_ABOVE_GROUND in told:
        agl_m = _number(told, HEIGHT_ABOVE_GROUND)
    elif ground_msl_at is None:
        raise ValueError(
            f"this world has no terrain to take {HEIGHT_ABOVE_SEA_LEVEL} above: "
            f"say {HEIGHT_ABOVE_GROUND}")
    else:
        agl_m = _number(told, HEIGHT_ABOVE_SEA_LEVEL) - ground_msl_at(latitude_deg, longitude_deg)
        if not math.isfinite(agl_m):
            raise ValueError(
                f"this world has no terrain under that place to take {HEIGHT_ABOVE_SEA_LEVEL} "
                f"above: say {HEIGHT_ABOVE_GROUND}")
    return SaidPose(
        Pose(latitude_deg, longitude_deg, agl_m, _number(told, "yaw_deg"),
             _number(told, "roll_deg", LEVEL_FLIGHT_DEG),
             _number(told, "pitch_deg", LEVEL_FLIGHT_DEG)),
        _number(told, SAID_AT) if SAID_AT in told else None)


def _number(told: dict[str, object], name: str, left_out: float | None = None) -> float:
    if name not in told:
        if left_out is None:
            raise ValueError(f"a pose says its {name}")
        return left_out
    value = told[name]
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        raise ValueError(f"{name} is not a number")
    return float(value)


def lines_of_datagrams(listening: socket.socket) -> Iterator[str]:
    """The lines of every datagram that arrives on a bound UDP socket, until it is closed."""
    listening.settimeout(DATAGRAM_WAITED_FOR_S)
    while True:
        try:
            datagram = listening.recv(LARGEST_DATAGRAM_BYTES)
        except TimeoutError:
            continue
        except OSError:
            return
        yield from datagram.decode("utf-8", errors="replace").splitlines()


def _to_standard_error(what: str) -> None:
    print(f"virtual-uav-camera: {what}", file=sys.stderr, flush=True)


class PosesSaidInLines:
    """The poses a flight says line by line, read on a thread of their own so that each keeps
    the moment it arrived. A line that says no pose is passed over, and what was wrong with
    it is said once until something else is wrong."""

    def __init__(self, lines: Iterable[str], ground_msl_at: TerrainMslAt | None, *,
                 now_fn: Callable[[], float] = time.time,
                 said: Callable[[str], None] = _to_standard_error,
                 closes: Callable[[], None] | None = None) -> None:
        self._lines = lines
        self._ground_msl_at = ground_msl_at
        self._now = now_fn
        self._say = said
        self._closes = closes
        self._newest = NewestPose()
        threading.Thread(target=self._read_the_lines, name="pose-lines", daemon=True).start()

    def newest_pose(self, timeout_s: float) -> ArrivedPose | None:
        return self._newest.newest_pose(timeout_s)

    def close(self) -> None:
        self._newest.close()
        if self._closes is not None:
            self._closes()

    def _read_the_lines(self) -> None:
        last_said: str | None = None
        for line in self._lines:
            if not line.strip():
                continue
            try:
                said = pose_said_in(line, self._ground_msl_at)
            except ValueError as no_pose:
                if str(no_pose) != last_said:
                    last_said = str(no_pose)
                    self._say(f"a line said no pose: {no_pose}")
                continue
            self._newest.arrived(
                said.pose, self._now() if said.said_at_s is None else said.said_at_s)
