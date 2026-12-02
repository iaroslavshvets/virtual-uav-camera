"""Scene light: what the air and the light between the ground and the camera do to the
picture of the ground, before the camera's own sensor sees it.

The air is haze, fog, cloud dimming and rain. Haze is drawn pixel by pixel: the air lets
through less of the ground's colour the farther the ground lies along the pixel's ray, by the
visibility, and fills in its own light, which glows toward a sun the conditions place. Fog,
cloud and rain are each a controllable knob rather than a calibrated atmospheric model. The light is the imagery's own
unless a frame's conditions say where the sun stands: then it is the daylight that sun leaves
on the ground, dimmer and of another colour, with no shadow drawn. Where a pixel sees past the
ground the imagery is drawn for, the air is all there is to show: ground too far to draw,
fading into the haze toward the horizon, and a plain sky above it, with no clouds and no sun.
"""
from __future__ import annotations

import math
from typing import cast

import numpy as np

from .arrays import Float32Array, FloatArray, UInt8Array
from .conditions import CAMERA_GAMMA, EIGHT_BIT_LEVEL_RANGE, FrameConditions
from .daylight import daylight
from .ground_view import (
    GROUND_DRAWN_OUT_TO_AGL,
    IMAGERY_FADES_FROM_AGL,
    BeyondTheDrawnGround,
    GroundView,
    RaysOfAView,
)

CLEAR_AIR_VISIBILITY_KM = 200.0
LOWEST_VISIBILITY_KM = 0.05
METRES_PER_KILOMETRE = 1000.0
HAZE_SEEN_AT = 1e-4
CLOUD_SEEN_AT = 1e-4
# Full haze leaves this share of the ground's own colour and fills the rest with haze grey.
HAZE_SHARE_AT_FULL_HAZE = 0.78
HAZE_GREY_LEVEL = 190.0
DIMMING_UNDER_FULL_CLOUD = 0.35
# Visibility is the distance at which the air leaves a fiftieth of a far object's contrast.
CONTRAST_LEFT_AT_THE_VISIBILITY_LOG = math.log(50.0)
HORIZON_HAZE_COLOUR = (198.0, 210.0, 222.0)
# Dust and droplets send most of the light they scatter onward, close to the way it was
# going: the Henyey-Greenstein asymmetry of continental haze.
HAZE_FORWARD_SCATTERING = 0.7
# Of the light haze sends to the camera, this share has been scattered before and so comes
# from all round, however the sun stands.
HAZE_LIT_FROM_ALL_ROUND = 0.5
ZENITH_SKY_COLOUR = (96.0, 146.0, 212.0)
SKY_IS_ZENITH_BLUE_FROM_DEG = 35.0
# The sky turns blue quickly above the horizon and slowly after.
SKY_BLUE_GROWTH = 0.6
RAIN_STREAKS_IN_NO_RAIN = 4
RAIN_STREAKS_PER_PICTURE_SIDE_PX = 0.22
RAIN_STREAK_LENGTH_IN_NO_RAIN = 0.01
RAIN_STREAK_LENGTH_GROWTH = 0.04
SHORTEST_RAIN_STREAK_PX = 2
RAIN_STREAK_SLANT = 4
RAIN_STREAK_COLOUR = (155.0, 165.0, 170.0)
RAIN_STREAK_WIDTH_PX = 1
RAIN_STREAK_WEIGHT_IN_NO_RAIN = 0.35
RAIN_STREAK_WEIGHT_GROWTH = 0.65


class SceneLight:
    """The picture of the ground as it reaches the camera through the air. The streaks of rain
    are drawn from the camera's own random numbers, so a seeded camera rains the same."""

    def __init__(self, out_width: int, out_height: int, out_px: int,
                 rng: np.random.Generator) -> None:
        self._out_width = out_width
        self._out_height = out_height
        self._out_px = out_px
        self._rng = rng

    def through_the_air(
        self,
        ground: GroundView,
        agl_m: float,
        conditions: FrameConditions,
    ) -> UInt8Array | Float32Array:
        visibility_km = max(
            LOWEST_VISIBILITY_KM, float(conditions.get("visibility_km", CLEAR_AIR_VISIBILITY_KM)))
        fog = _as_a_share(conditions.get("fog", 0.0))
        rain = _as_a_share(conditions.get("rain", 0.0))
        cloud = _as_a_share(conditions.get("cloud", 0.0))
        seen: UInt8Array | Float32Array = ground.pixels
        sines_below_the_horizon: FloatArray | None = None
        if ground.beyond is not None:
            seen = _with_the_far_ground_and_the_sky(ground.pixels, ground.beyond)
            sines_below_the_horizon = ground.beyond.sine_below_the_horizon
        elif "visibility_km" in conditions and ground.rays is not None:
            sines_below_the_horizon = ground.rays.sines_below_the_horizon()
        if sines_below_the_horizon is not None:
            seen = _through_the_haze(
                seen, sines_below_the_horizon, agl_m, visibility_km * METRES_PER_KILOMETRE,
                _glow_of_the_haze(ground.rays, conditions))
        if fog > HAZE_SEEN_AT or cloud > CLOUD_SEEN_AT:
            dimmed = seen.astype(np.float32) * (1.0 - DIMMING_UNDER_FULL_CLOUD * cloud)
            seen = np.clip(
                dimmed * (1.0 - HAZE_SHARE_AT_FULL_HAZE * fog)
                + HAZE_GREY_LEVEL * (HAZE_SHARE_AT_FULL_HAZE * fog), *EIGHT_BIT_LEVEL_RANGE)
        if "sun_elevation_deg" in conditions:
            seen = _lit_by(seen, conditions["sun_elevation_deg"])
        if rain > 0:
            seen = self._rained_on(seen, rain)
        return seen

    def _rained_on(self, seen: UInt8Array | Float32Array, rain: float) -> Float32Array:
        import cv2

        streaks = np.zeros_like(seen, dtype=np.float32)
        count = int(RAIN_STREAKS_IN_NO_RAIN + rain * self._out_px * RAIN_STREAKS_PER_PICTURE_SIDE_PX)
        length = max(SHORTEST_RAIN_STREAK_PX, int(self._out_px * (
            RAIN_STREAK_LENGTH_IN_NO_RAIN + RAIN_STREAK_LENGTH_GROWTH * rain)))
        for _ in range(count):
            x = int(self._rng.integers(0, self._out_width))
            y = int(self._rng.integers(-length, self._out_height))
            cv2.line(streaks, (x, y),
                     (min(self._out_width - 1, x + length // RAIN_STREAK_SLANT),
                      min(self._out_height - 1, y + length)),
                     RAIN_STREAK_COLOUR, RAIN_STREAK_WIDTH_PX, cv2.LINE_AA)
        return cast(Float32Array, np.clip(
            seen.astype(np.float32)
            + streaks * (RAIN_STREAK_WEIGHT_IN_NO_RAIN + RAIN_STREAK_WEIGHT_GROWTH * rain),
            *EIGHT_BIT_LEVEL_RANGE))


def _with_the_far_ground_and_the_sky(pixels: UInt8Array,
                                     beyond: BeyondTheDrawnGround) -> Float32Array:
    """The picture with what lies past its drawn ground, before the air is drawn over it:
    below the horizon the far ground's colour, with the drawn ground giving way to it evenly
    over its last stretch; above the horizon the sky, the haze's colour at the horizon and
    blue overhead."""
    sine = beyond.sine_below_the_horizon
    far_ground_s_share = np.where(
        beyond.drawn,
        np.clip((beyond.range_in_agl - IMAGERY_FADES_FROM_AGL)
                / (GROUND_DRAWN_OUT_TO_AGL - IMAGERY_FADES_FROM_AGL), 0.0, 1.0),
        1.0)[..., None]
    ground = (pixels * (1.0 - far_ground_s_share)
              + np.array(beyond.far_ground_colour) * far_ground_s_share)
    above_the_horizon_deg = np.degrees(np.arcsin(np.clip(-sine, 0.0, 1.0)))
    blue = (np.clip(above_the_horizon_deg / SKY_IS_ZENITH_BLUE_FROM_DEG, 0.0, 1.0)
            ** SKY_BLUE_GROWTH)[..., None]
    sky = np.array(HORIZON_HAZE_COLOUR) * (1.0 - blue) + np.array(ZENITH_SKY_COLOUR) * blue
    return np.where((sine > 0.0)[..., None], ground, sky).astype(np.float32)


def _through_the_haze(seen: UInt8Array | Float32Array, sines_below_the_horizon: FloatArray,
                      agl_m: float, visibility_m: float,
                      glow: FloatArray | None) -> Float32Array:
    """The picture with every pixel's ground seen through the air between it and the camera:
    what the air lets through of the ground's colour, and the haze's own light for the rest,
    ``glow`` times as bright as haze lit evenly where a glow is given. The sky is left as it
    is."""
    below_the_horizon = sines_below_the_horizon > 0.0
    slant_m = agl_m / np.where(below_the_horizon, sines_below_the_horizon, 1.0)
    seen_through = np.where(
        below_the_horizon,
        np.exp(-CONTRAST_LEFT_AT_THE_VISIBILITY_LOG * slant_m / visibility_m), 1.0)[..., None]
    haze_light: FloatArray = np.array(HORIZON_HAZE_COLOUR, dtype=np.float64)
    if glow is not None:
        haze_light = haze_light * glow[..., None]
    hazed: FloatArray = seen * seen_through + haze_light * (1.0 - seen_through)
    return np.clip(hazed, *EIGHT_BIT_LEVEL_RANGE).astype(np.float32)


def _glow_of_the_haze(rays: RaysOfAView | None,
                      conditions: FrameConditions) -> FloatArray | None:
    """How many times as bright as haze lit evenly the haze along each ray is, under a sun the
    conditions place: brighter toward it and duller away from it, by how dust and droplets
    scatter light. None where there is no sun or no ray to tell by, and the haze is lit
    evenly."""
    if rays is None or "sun_elevation_deg" not in conditions:
        return None
    toward_the_sun = rays.cosines_of_the_angle_from_the_sun(
        conditions["sun_elevation_deg"], conditions.get("sun_azimuth_deg", 0.0))
    onward = HAZE_FORWARD_SCATTERING
    scattered_this_way = (1.0 - onward**2) / (
        1.0 + onward**2 - 2.0 * onward * toward_the_sun) ** 1.5
    return HAZE_LIT_FROM_ALL_ROUND + (1.0 - HAZE_LIT_FROM_ALL_ROUND) * scattered_this_way


def _lit_by(seen: UInt8Array | Float32Array, sun_elevation_deg: float) -> Float32Array:
    """The picture as a sun this high lights it: each colour as bright as that sun's daylight
    leaves it, in a picture that shows light as a camera does."""
    light_shown = (np.array(daylight(sun_elevation_deg), dtype=np.float64)
                   ** (1.0 / CAMERA_GAMMA)).astype(np.float32)
    return (seen.astype(np.float32) * light_shown).astype(np.float32)


def _as_a_share(value: float) -> float:
    return float(np.clip(value, 0.0, 1.0))
