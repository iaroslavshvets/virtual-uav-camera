"""The ground view: the first of the three stages a synthetic camera frame is made in, and what
it hands the scene light.

The imagery is drawn for the ground out to ``GROUND_DRAWN_OUT_TO_AGL`` heights above ground
from the aircraft; a ray that meets the ground farther off, or looks at the horizon or above
it, has no imagery to show. What the scene light needs to fill those pixels in travels with
the picture.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .arrays import BoolArray, FloatArray, UInt8Array

# Near-horizon ground intersections run to infinity; the imagery is drawn no farther than this
# many heights above ground from the aircraft.
GROUND_DRAWN_OUT_TO_AGL = 6.0
# Over its last stretch the drawn ground gives way to the far ground, so the picture has no
# edge where the imagery ends.
IMAGERY_FADES_FROM_AGL = 4.5


@dataclass(frozen=True)
class BeyondTheDrawnGround:
    """What a picture sees past the ground its imagery is drawn for: which pixels' ground is
    ``drawn``, how far off a drawn pixel's ground lies in heights above ground, the sine of
    each ray's angle below the horizon (negative above it), and the colour of ground too far
    to draw."""

    drawn: BoolArray
    range_in_agl: FloatArray
    sine_below_the_horizon: FloatArray
    far_ground_colour: tuple[float, float, float]


@dataclass(frozen=True)
class RaysOfAView:
    """The ray through every pixel of a picture, by how far north, east and down it points.
    The rays are of no particular length."""

    north: FloatArray
    east: FloatArray
    down: FloatArray

    def sines_below_the_horizon(self) -> FloatArray:
        """The sine of each ray's angle below the horizon, negative above it."""
        return self.down / self._lengths()

    def cosines_of_the_angle_from_the_sun(self, sun_elevation_deg: float,
                                          sun_azimuth_deg: float) -> FloatArray:
        """The cosine of the angle between each ray and the way to the sun: 1 for a ray that
        looks at the sun, -1 for one that looks away from it."""
        elevation, azimuth = math.radians(sun_elevation_deg), math.radians(sun_azimuth_deg)
        level = math.cos(elevation)
        return (self.north * (level * math.cos(azimuth)) + self.east * (level * math.sin(azimuth))
                - self.down * math.sin(elevation)) / self._lengths()

    def _lengths(self) -> FloatArray:
        return np.sqrt(self.north**2 + self.east**2 + self.down**2)


@dataclass(frozen=True)
class GroundView:
    """The ground as a camera pose looks at it, before the air and the sensor: the imagery
    where each pixel's ray meets the ground, black where it meets none that is drawn.
    ``beyond`` is there when some pixel sees
    past the near ground; a picture of near ground alone has none. ``rays`` are the rays the
    picture was drawn along, for what the air does along them; the picture a level camera
    looking straight down draws without following rays has none."""

    pixels: UInt8Array
    beyond: BeyondTheDrawnGround | None = None
    rays: RaysOfAView | None = None
