"""Where the aircraft is and how it is turned, and where that points its camera."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Protocol, cast

import numpy as np

from .arrays import FloatArray
from .settings import CameraMount

# A ray this little below the horizon is taken to look at no ground.
HORIZON_MARGIN_DEG = 1.0
POSE_HEADER = "X-Camera-Pose"
POSE_PARTS_ON_THE_WIRE = (
    "latitude_deg", "longitude_deg", "agl_m", "yaw_deg", "roll_deg", "pitch_deg")


class AircraftPose(Protocol):
    """An aircraft's position, its height above the ground under it, and its attitude."""

    @property
    def latitude_deg(self) -> float: ...
    @property
    def longitude_deg(self) -> float: ...
    @property
    def agl_m(self) -> float: ...
    @property
    def yaw_deg(self) -> float: ...
    @property
    def roll_deg(self) -> float: ...
    @property
    def pitch_deg(self) -> float: ...


@dataclass(frozen=True)
class Pose:
    latitude_deg: float
    longitude_deg: float
    agl_m: float
    yaw_deg: float = 0.0
    roll_deg: float = 0.0
    pitch_deg: float = 0.0


def pose_on_the_wire(pose: AircraftPose) -> str:
    """The pose as one line of text, for a header beside the frame drawn from it."""
    return json.dumps({
        "latitude_deg": pose.latitude_deg, "longitude_deg": pose.longitude_deg,
        "agl_m": pose.agl_m, "yaw_deg": pose.yaw_deg, "roll_deg": pose.roll_deg,
        "pitch_deg": pose.pitch_deg})


def pose_off_the_wire(text: str) -> Pose:
    try:
        sent = cast(dict[str, object], json.loads(text))
        latitude_deg, longitude_deg, agl_m, yaw_deg, roll_deg, pitch_deg = (
            float(cast(float, sent[part])) for part in POSE_PARTS_ON_THE_WIRE)
    except (ValueError, KeyError, TypeError) as unreadable:
        raise ValueError("a pose is a place, a height above ground and an attitude") from unreadable
    pose = Pose(latitude_deg, longitude_deg, agl_m, yaw_deg, roll_deg, pitch_deg)
    if not all(math.isfinite(value) for value in (
            latitude_deg, longitude_deg, agl_m, yaw_deg, roll_deg, pitch_deg)):
        raise ValueError("a pose is made of finite numbers")
    return pose


def camera_to_ned(mount: CameraMount, yaw_deg: float, roll_deg: float,
                  pitch_deg: float) -> FloatArray:
    """The rotation that takes the camera's axes (image right, image down, optical axis) to
    north, east and down, for a camera mounted as ``mount`` says in an aircraft turned so."""
    if not all(math.isfinite(angle) for angle in (yaw_deg, roll_deg, pitch_deg)):
        raise ValueError("finite roll, pitch and heading are required for camera geometry")
    return _body_to_ned(roll_deg, pitch_deg, yaw_deg) @ _camera_to_body(mount)


def _camera_to_body(mount: CameraMount) -> FloatArray:
    down = math.radians(mount.tilt_down_from_horizontal_deg)
    azimuth = math.radians(mount.tilt_azimuth_body_deg)
    optical = np.array([math.cos(down) * math.cos(azimuth),
                        math.cos(down) * math.sin(azimuth),
                        math.sin(down)])
    image_right = np.array([-math.sin(azimuth), math.cos(azimuth), 0.0])
    image_down = np.cross(optical, image_right)
    roll = math.radians(mount.roll_about_boresight_deg)
    rolled_right = math.cos(roll) * image_right + math.sin(roll) * image_down
    rolled_down = -math.sin(roll) * image_right + math.cos(roll) * image_down
    return np.column_stack((rolled_right, rolled_down, optical))


def _body_to_ned(roll_deg: float, pitch_deg: float, yaw_deg: float) -> FloatArray:
    r, p, y = map(math.radians, (roll_deg, pitch_deg, yaw_deg))
    cr, sr, cp, sp, cy, sy = (math.cos(r), math.sin(r), math.cos(p),
                              math.sin(p), math.cos(y), math.sin(y))
    return np.array([
        [cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy],
        [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy],
        [-sp, sr * cp, cr * cp],
    ], dtype=np.float64)
