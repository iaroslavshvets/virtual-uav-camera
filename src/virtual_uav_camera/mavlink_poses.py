"""Poses read over MAVLink: the true pose a simulated aircraft's flight controller reports of
itself in SIM_STATE, which ArduPilot's SITL sends. Never the flight controller's own estimate
of where it is, which strays from the truth without a trusted GPS: a camera shows where the
aircraft is, not where it thinks it is.

This is the one part of the application that needs pymavlink, and it asks for it only when a
link is opened.
"""
from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from typing import Protocol, cast

from .live_camera import ArrivedPose, NewestPose
from .pose import Pose
from .terrain_tiles import TerrainMslAt

HEARTBEAT = "HEARTBEAT"
SIM_STATE = "SIM_STATE"
SIM_STATE_ID = 108
# pymavlink filters on a list of type names; a tuple is taken for one name and matches nothing.
MESSAGES_READ = [HEARTBEAT, SIM_STATE]
DEGREES_E7_A_DEGREE = 10_000_000
FINER_LATITUDE, FINER_LONGITUDE = "lat_int", "lon_int"
NOT_FILLED_IN = 0
MICROSECONDS_A_SECOND = 1_000_000
FULL_TURN_DEG = 360.0
# How long the reader waits on the link before it looks whether it was closed.
LINK_READ_WAITED_FOR_S = 0.1
READER_STOPPED_WITHIN_S = 1.0
# Standing on the ground, a camera still looks at it from under the fuselage.
CAMERA_HEIGHT_ON_THE_GROUND_M = 0.3
# A camera is one more component of the aircraft, whose system ArduPilot's SITL numbers 1.
THE_AIRCRAFT_S_SYSTEM_ID = 1
DEFAULT_POSES_A_SECOND = 30.0


class MavlinkMessage(Protocol):
    def get_type(self) -> str: ...
    def get_srcSystem(self) -> int: ...
    def get_srcComponent(self) -> int: ...


class SimulatorState(MavlinkMessage, Protocol):
    """SIM_STATE: a place in degrees (``lat``, ``lon``), an altitude above sea level in
    metres (``alt``) and an attitude in radians (``roll``, ``pitch``, ``yaw``). MAVLink 2
    says the place again in degrees times ten million (``lat_int``, ``lon_int``), which is
    finer than a float holds and is zero when it is not filled in; MAVLink 1 has no such
    fields."""

    def to_dict(self) -> dict[str, float]: ...


class LinkCommands(Protocol):
    def command_long_send(
        self, target_system: int, target_component: int, command: int,
        confirmation: int, param1: float, param2: float, param3: float,
        param4: float, param5: float, param6: float, param7: float,
    ) -> None: ...


class MavlinkLink(Protocol):
    """A MAVLink connection, as pymavlink opens it."""

    @property
    def mav(self) -> LinkCommands: ...
    def recv_match(
        self, *, type: list[str] | None = ..., blocking: bool = ...,
        timeout: float | None = ...,
    ) -> MavlinkMessage | None: ...
    def close(self) -> None: ...


class PosesOverMavlink:
    """The simulated aircraft's true pose over a MAVLink link of the camera's own: SIM_STATE
    gives its place, attitude and altitude, taken above the ground ``ground_msl_at`` puts
    under it and never lower than a camera hangs over the ground it stands on. The autopilot
    is asked once, when its heartbeat is first heard, to send SIM_STATE ``poses_a_second``
    times a second. The link is read on a thread of its own, so each pose keeps the moment it
    arrived, as a camera exposes whether or not anything is reading it."""

    def __init__(self, link: MavlinkLink, ground_msl_at: TerrainMslAt, *,
                 poses_a_second: float = DEFAULT_POSES_A_SECOND,
                 now_fn: Callable[[], float] = time.monotonic) -> None:
        self._link = link
        self._ground_msl_at = ground_msl_at
        self._poses_a_second = poses_a_second
        self._now = now_fn
        self._asked_for_the_poses = False
        self._newest = NewestPose()
        self._open = True
        self._reader = threading.Thread(
            target=self._read_until_closed, name="mavlink-poses", daemon=True)
        self._reader.start()

    @classmethod
    def connect(cls, endpoint: str, ground_msl_at: TerrainMslAt, *,
                poses_a_second: float = DEFAULT_POSES_A_SECOND,
                system_id: int = THE_AIRCRAFT_S_SYSTEM_ID,
                now_fn: Callable[[], float] = time.monotonic) -> PosesOverMavlink:
        """The poses said on the link pymavlink opens at ``endpoint`` (``tcp:HOST:PORT``,
        ``udpin:HOST:PORT`` and its other forms), in one attempt: a port nothing serves yet
        raises, and whoever wants the poses tries again."""
        try:
            from pymavlink import mavutil
        except ImportError as not_installed:
            raise ValueError(
                "reading poses over MAVLink needs pymavlink, which is not installed"
            ) from not_installed

        return cls(cast(MavlinkLink, mavutil.mavlink_connection(
            endpoint, source_system=system_id,
            source_component=mavutil.mavlink.MAV_COMP_ID_CAMERA, retries=0)),
            ground_msl_at, poses_a_second=poses_a_second, now_fn=now_fn)

    def newest_pose(self, timeout_s: float) -> ArrivedPose | None:
        """The pose of the last SIM_STATE that arrived and when it arrived, waited for up to
        ``timeout_s`` when none has arrived since the last one handed out. The poses that
        arrived meanwhile are dropped, as a camera's one-frame buffer drops the exposures
        nobody read: a slow reader never sees an old pose as new."""
        return self._newest.newest_pose(timeout_s)

    def close(self) -> None:
        self._open = False
        self._newest.close()
        self._reader.join(timeout=READER_STOPPED_WITHIN_S)
        self._link.close()

    def _read_until_closed(self) -> None:
        """Each wait ends with everything sent meanwhile read in one go, and only the newest
        pose kept, stamped when the reader got to it: a reader held up finds a backlog of
        stale poses, not fresh exposures, and a camera's one-frame buffer holds the latest."""
        while self._open:
            try:
                received = self._link.recv_match(
                    type=MESSAGES_READ, blocking=True, timeout=LINK_READ_WAITED_FOR_S)
                if received is None:
                    continue
                arrived_s = self._now()
                newest_state: SimulatorState | None = None
                while received is not None:
                    if received.get_type() == HEARTBEAT:
                        self._ask_for_the_poses_once(received)
                    elif received.get_type() == SIM_STATE:
                        newest_state = cast(SimulatorState, received)
                    received = self._link.recv_match(type=MESSAGES_READ, blocking=False)
            except OSError:
                return
            pose = None if newest_state is None else self._pose_of(newest_state)
            if pose is not None:
                self._newest.arrived(pose, arrived_s)

    def _pose_of(self, state: SimulatorState) -> Pose | None:
        """The pose a SIM_STATE says; none over ground the world has no terrain for."""
        said = state.to_dict()
        finer_place = (said.get(FINER_LATITUDE, NOT_FILLED_IN),
                       said.get(FINER_LONGITUDE, NOT_FILLED_IN))
        latitude_deg, longitude_deg = (
            (said["lat"], said["lon"]) if finer_place == (NOT_FILLED_IN, NOT_FILLED_IN)
            else (finer_place[0] / DEGREES_E7_A_DEGREE, finer_place[1] / DEGREES_E7_A_DEGREE))
        ground_msl_m = self._ground_msl_at(latitude_deg, longitude_deg)
        if not math.isfinite(ground_msl_m):
            return None
        return Pose(
            latitude_deg, longitude_deg,
            max(CAMERA_HEIGHT_ON_THE_GROUND_M, said["alt"] - ground_msl_m),
            math.degrees(said["yaw"]) % FULL_TURN_DEG,
            math.degrees(said["roll"]), math.degrees(said["pitch"]))

    def _ask_for_the_poses_once(self, heartbeat: MavlinkMessage) -> None:
        from pymavlink import mavutil

        if (self._asked_for_the_poses
                or heartbeat.get_srcComponent() != mavutil.mavlink.MAV_COMP_ID_AUTOPILOT1):
            return
        self._link.mav.command_long_send(
            heartbeat.get_srcSystem(), heartbeat.get_srcComponent(),
            mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
            SIM_STATE_ID, round(MICROSECONDS_A_SECOND / self._poses_a_second), 0, 0, 0, 0, 0)
        self._asked_for_the_poses = True
