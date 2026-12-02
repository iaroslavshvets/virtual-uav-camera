"""The conditions a frame is drawn under."""
from __future__ import annotations

from typing import TypedDict

#: The levels an 8-bit picture holds.
EIGHT_BIT_LEVEL_RANGE = (0, 255)
#: A camera's picture is brighter than the light it shows by the light's power of one over this.
CAMERA_GAMMA = 2.2


class FrameConditions(TypedDict, total=False):
    """The conditions one synthetic camera frame is drawn under: where the sun stands, the
    weather between the ground and the camera, and what the camera's sensor is set or
    commanded to. What is left out is the imagery's own light, clear air or the sensor's own
    setting."""

    blur_px: float
    noise_std: float
    exposure_gain: float
    visibility_km: float
    fog: float
    rain: float
    cloud: float
    sun_elevation_deg: float
    sun_azimuth_deg: float
