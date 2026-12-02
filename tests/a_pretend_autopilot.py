"""A pretend autopilot for the tests: the MAVLink 2 packets ArduPilot's SITL
sends a camera, a heartbeat and its true pose in SIM_STATE, and what it is asked for in
return."""
from __future__ import annotations

import math
from typing import Protocol, cast

FIXED_WING = 1
ARDUPILOT = 3
THE_AIRCRAFT = 1
THE_AUTOPILOT = 1
DEGREES_E7_A_DEGREE = 10_000_000
STILL = 0.0
COMMAND_LONG = "COMMAND_LONG"


class _Message(Protocol):
    param1: float
    param2: float

    def pack(self, mav: object) -> bytes: ...
    def get_type(self) -> str: ...


class _Mavlink(Protocol):
    def heartbeat_encode(self, type: int, autopilot: int, base_mode: int, custom_mode: int,
                         system_status: int) -> _Message: ...

    def sim_state_encode(
        self, q1: float, q2: float, q3: float, q4: float, roll: float, pitch: float,
        yaw: float, xacc: float, yacc: float, zacc: float, xgyro: float, ygyro: float,
        zgyro: float, lat: float, lon: float, alt: float, std_dev_horz: float,
        std_dev_vert: float, vn: float, ve: float, vd: float, lat_int: int, lon_int: int,
    ) -> _Message: ...

    def parse_buffer(self, received: bytes) -> list[_Message] | None: ...


class PretendAutopilot:
    def __init__(self) -> None:
        from pymavlink.dialects.v20 import ardupilotmega

        self._mav = cast(_Mavlink, ardupilotmega.MAVLink(
            None, srcSystem=THE_AIRCRAFT, srcComponent=THE_AUTOPILOT))

    def heartbeat(self) -> bytes:
        return self._mav.heartbeat_encode(FIXED_WING, ARDUPILOT, 0, 0, 0).pack(self._mav)

    def true_pose(self, latitude_deg: float, longitude_deg: float, altitude_msl_m: float,
                  yaw_deg: float = 0.0, roll_deg: float = 0.0, pitch_deg: float = 0.0) -> bytes:
        return self._mav.sim_state_encode(
            q1=1.0, q2=0.0, q3=0.0, q4=0.0,
            roll=math.radians(roll_deg), pitch=math.radians(pitch_deg),
            yaw=math.radians(yaw_deg),
            xacc=STILL, yacc=STILL, zacc=STILL, xgyro=STILL, ygyro=STILL, zgyro=STILL,
            lat=latitude_deg, lon=longitude_deg, alt=altitude_msl_m,
            std_dev_horz=STILL, std_dev_vert=STILL, vn=STILL, ve=STILL, vd=STILL,
            lat_int=round(latitude_deg * DEGREES_E7_A_DEGREE),
            lon_int=round(longitude_deg * DEGREES_E7_A_DEGREE),
        ).pack(self._mav)

    def message_intervals_asked_for(self, received: bytes) -> list[tuple[int, float]]:
        """Each message's id and the interval, in microseconds, it was asked to be sent at."""
        return [(round(command.param1), command.param2)
                for command in self._mav.parse_buffer(received) or []
                if command.get_type() == COMMAND_LONG]
