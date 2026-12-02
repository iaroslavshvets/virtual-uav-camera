"""The camera's sensor: what the camera itself does to the picture that reaches it. Blur, an
exposure that makes up for the daylight, one that drifts and one that is commanded, and
noise, ending in the 8-bit picture a camera hands over.

These soften the picture; they do not model the UAV-to-satellite appearance gap.
"""
from __future__ import annotations

import numpy as np

from .arrays import Float32Array, UInt8Array
from .conditions import CAMERA_GAMMA, EIGHT_BIT_LEVEL_RANGE, FrameConditions
from .daylight import brightening_for, daylight
from .settings import UNCHANGED_EXPOSURE_GAIN

# A wider blur takes seconds a frame, and past this the picture is mush anyway.
BLUR_SIGMA_LIMIT_PX = 16.0
BLUR_SEEN_AT_SIGMA_PX = 0.3
BLUR_PX_UNDER_FULL_RAIN = 0.8
EXPOSURE_DRIFT_STEP = 0.01


class CameraSensor:
    """``blur_px``, in pixels of the frame, ``noise_std`` and ``exposure_jitter`` are the
    sensor's own; a frame's conditions override the first two and command ``exposure_gain`` for that frame, while
    ``exposure_jitter`` bounds the sensor's own slow drift. Under a sun the conditions place,
    the sensor exposes for that sun's daylight as far as its exposure reaches."""

    def __init__(self, blur_px: float, exposure_jitter: float, noise_std: float,
                 rng: np.random.Generator) -> None:
        self._blur_px = blur_px
        self._exposure_jitter = exposure_jitter
        self._noise_std = noise_std
        self._rng = rng
        self._drifting_exposure_gain = UNCHANGED_EXPOSURE_GAIN

    def exposed(
        self,
        seen: UInt8Array | Float32Array,
        conditions: FrameConditions,
    ) -> UInt8Array:
        """The 8-bit frame of the picture ``seen``."""
        import cv2

        blur_px = float(conditions.get("blur_px", self._blur_px))
        noise_std = float(conditions.get("noise_std", self._noise_std))
        exposure_gain = float(conditions.get("exposure_gain", UNCHANGED_EXPOSURE_GAIN))
        rain = float(np.clip(conditions.get("rain", 0.0), 0.0, 1.0))
        if rain > 0:
            blur_px += BLUR_PX_UNDER_FULL_RAIN * rain
        picture = seen
        if blur_px > 0:
            sigma = min(BLUR_SIGMA_LIMIT_PX, blur_px)
            if sigma > BLUR_SEEN_AT_SIGMA_PX:
                picture = cv2.GaussianBlur(picture, (0, 0), sigmaX=float(sigma))
        if "sun_elevation_deg" in conditions:
            exposed_for_the_light = brightening_for(
                daylight(conditions["sun_elevation_deg"])) ** (1.0 / CAMERA_GAMMA)
            picture = np.clip(
                picture.astype(np.float32) * exposed_for_the_light, *EIGHT_BIT_LEVEL_RANGE)
        if self._exposure_jitter > 0:
            self._drifting_exposure_gain = float(np.clip(
                self._drifting_exposure_gain + self._rng.normal(0, EXPOSURE_DRIFT_STEP),
                UNCHANGED_EXPOSURE_GAIN - self._exposure_jitter,
                UNCHANGED_EXPOSURE_GAIN + self._exposure_jitter))
            picture = np.clip(
                picture.astype(np.float32) * self._drifting_exposure_gain, *EIGHT_BIT_LEVEL_RANGE)
        if exposure_gain != UNCHANGED_EXPOSURE_GAIN:
            picture = np.clip(picture.astype(np.float32) * exposure_gain, *EIGHT_BIT_LEVEL_RANGE)
        if noise_std > 0:
            noisy: Float32Array = picture.astype(np.float32)
            noisy += noise_std * self._rng.standard_normal(picture.shape, dtype=np.float32)
            picture = np.clip(noisy, *EIGHT_BIT_LEVEL_RANGE, out=noisy)
        return np.asarray(picture, dtype=np.uint8)
