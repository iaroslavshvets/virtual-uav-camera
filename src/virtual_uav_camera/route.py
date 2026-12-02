"""A route as a waypoints file (QGC WPL 110) says it: every position in the order it is flown,
each at the height its row gives in the frame its row names."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

WAYPOINTS_HEADER = "QGC WPL 110"
WAYPOINTS_FIELDS = 12
SEQUENCE_FIELD = 0
FRAME_FIELD = 2
COMMAND_FIELD = 3
JUMP_TARGET_FIELD = 4
LATITUDE_FIELD = 8
LONGITUDE_FIELD = 9
ALTITUDE_FIELD = 10
DO_JUMP_COMMAND = 177
ABOVE_SEA_LEVEL_MAV_FRAMES = frozenset({0, 5})
ABOVE_HOME_MAV_FRAMES = frozenset({3, 6})
ABOVE_TERRAIN_MAV_FRAMES = frozenset({10, 11})
HIGHEST_LATITUDE_DEG = 90.0
HIGHEST_LONGITUDE_DEG = 180.0


class AltitudeFrame(Enum):
    ABOVE_SEA_LEVEL = "above sea level"
    ABOVE_HOME = "above home"
    ABOVE_TERRAIN = "above terrain"


@dataclass(frozen=True)
class RoutePoint:
    latitude_deg: float
    longitude_deg: float
    altitude_m: float
    frame: AltitudeFrame


@dataclass(frozen=True)
class _MissionItem:
    sequence: int
    position: RoutePoint | None
    jumps_to_sequence: int | None


def route_of(waypoints_text: str) -> list[RoutePoint]:
    """The positions a waypoints file flies through, in the order it flies them. The first is
    home, above sea level whatever frame its row names. A jump back is followed once, so the
    leg that closes its loop is part of the route."""
    lines = [line.strip() for line in waypoints_text.splitlines()]
    if WAYPOINTS_HEADER not in lines:
        raise ValueError(f"a waypoints file starts with {WAYPOINTS_HEADER}")
    items = [_item_of(line) for line in lines
             if line and not line.startswith("#") and not line.upper().startswith("QGC WPL")]
    index_of_sequence = {item.sequence: index for index, item in enumerate(items)}
    route: list[RoutePoint] = []
    jumps_followed: set[int] = set()
    index = 0
    while index < len(items):
        item = items[index]
        index += 1
        if item.position is not None:
            position = item.position
            if not route:
                position = RoutePoint(position.latitude_deg, position.longitude_deg,
                                      position.altitude_m, AltitudeFrame.ABOVE_SEA_LEVEL)
            route.append(position)
        elif item.jumps_to_sequence is not None and item.sequence not in jumps_followed:
            if item.jumps_to_sequence not in index_of_sequence:
                raise ValueError(
                    f"item {item.sequence} jumps to item {item.jumps_to_sequence}, "
                    "which the file does not hold")
            jumps_followed.add(item.sequence)
            index = index_of_sequence[item.jumps_to_sequence]
    if not route:
        raise ValueError("the waypoints file names no position")
    return route


def _item_of(line: str) -> _MissionItem:
    fields = line.split()
    if len(fields) != WAYPOINTS_FIELDS:
        raise ValueError(f"a waypoints row holds {WAYPOINTS_FIELDS} fields: {line!r}")
    sequence, command = int(fields[SEQUENCE_FIELD]), int(fields[COMMAND_FIELD])
    if command == DO_JUMP_COMMAND:
        return _MissionItem(sequence, None, int(float(fields[JUMP_TARGET_FIELD])))
    latitude, longitude = float(fields[LATITUDE_FIELD]), float(fields[LONGITUDE_FIELD])
    names_a_position = (
        (latitude != 0.0 or longitude != 0.0)
        and abs(latitude) <= HIGHEST_LATITUDE_DEG and abs(longitude) <= HIGHEST_LONGITUDE_DEG)
    if not names_a_position:
        return _MissionItem(sequence, None, None)
    return _MissionItem(
        sequence,
        RoutePoint(latitude, longitude, float(fields[ALTITUDE_FIELD]),
                   _frame_of(int(fields[FRAME_FIELD]))),
        None)


def _frame_of(mav_frame: int) -> AltitudeFrame:
    if mav_frame in ABOVE_SEA_LEVEL_MAV_FRAMES:
        return AltitudeFrame.ABOVE_SEA_LEVEL
    if mav_frame in ABOVE_TERRAIN_MAV_FRAMES:
        return AltitudeFrame.ABOVE_TERRAIN
    return AltitudeFrame.ABOVE_HOME
