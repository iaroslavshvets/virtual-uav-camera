"""Daylight: how much light, and of what colour, the sun's elevation leaves on level ground
under a clear sky, and how far a camera's exposure makes up for it.

The light is counted against the sun overhead, under which it is white: that is the light a
world's imagery is taken to show. By day it is the sun's beam, reddened by the air it crosses,
and the half of what the air scatters out of the beam that still comes down as skylight. Once
the sun has set it is the sky's own blue glow, as bright as sunset and civil dusk are
measured to be. No shadow and no shading of slopes comes from it.
"""
from __future__ import annotations

import math

# Illuminance on level ground under a clear sky, as commonly tabulated (lux).
BRIGHTEST_SUNLIGHT_LUX = 120_000.0
SUNSET_LUX = 400.0
CIVIL_DUSK_LUX = 3.4
CIVIL_DUSK_DEG = -6.0
OVERHEAD_DEG = 90.0
# The wavelengths a camera's red, green and blue channels see most of, in micrometres.
CHANNEL_WAVELENGTHS_UM = (0.61, 0.55, 0.465)
# Rayleigh scattering by the air above sea level thins a vertical beam by
# exp(-RAYLEIGH_DEPTH_AT_ONE_UM * wavelength ** RAYLEIGH_WAVELENGTH_POWER).
RAYLEIGH_DEPTH_AT_ONE_UM = 0.008735
RAYLEIGH_WAVELENGTH_POWER = -4.08
# Dust and droplets in clean continental air thin every colour's beam alike.
AEROSOL_DEPTH = 0.1
SCATTERED_LIGHT_THAT_COMES_DOWN = 0.5
# Kasten and Young's air mass: how many vertical thicknesses of air a beam from a sun at an
# elevation crosses.
AIR_MASS_HORIZON_TERM = 0.50572
AIR_MASS_ELEVATION_OFFSET_DEG = 6.07995
AIR_MASS_POWER = -1.6364
LUMINANCE_OF_RED_GREEN_BLUE = (0.2126, 0.7152, 0.0722)
# From a daylight exposure to the longest a frame allows at the highest gain.
EXPOSURE_RANGE_STOPS = 11

Light = tuple[float, float, float]


def daylight(sun_elevation_deg: float) -> Light:
    """The red, green and blue light on level ground under a sun this high, each as a share
    of what the sun overhead leaves there."""
    by_day = _sunlit(sun_elevation_deg)
    overhead = _sunlit(OVERHEAD_DEG)
    glow = (SUNSET_LUX / BRIGHTEST_SUNLIGHT_LUX) * 10.0 ** (
        -abs(sun_elevation_deg) / _TWILIGHT_FADES_TENFOLD_EVERY_DEG)
    red, green, blue = (
        day / at_its_most + glow * sky
        for day, at_its_most, sky in zip(by_day, overhead, _SKY_GLOW_COLOUR, strict=False))
    return red, green, blue


def luminance_of(light: Light) -> float:
    return sum(weight * channel for weight, channel in zip(LUMINANCE_OF_RED_GREEN_BLUE, light, strict=False))


def brightening_for(light: Light) -> float:
    """How many times over a camera brightens its picture to expose for the light: all the
    way while its exposure can reach, and as far as it reaches in less light."""
    return min(2.0**EXPOSURE_RANGE_STOPS, 1.0 / luminance_of(light))


def _sunlit(sun_elevation_deg: float) -> Light:
    if sun_elevation_deg <= 0.0:
        return 0.0, 0.0, 0.0
    sine = math.sin(math.radians(sun_elevation_deg))
    air_mass = 1.0 / (sine + AIR_MASS_HORIZON_TERM * (
        sun_elevation_deg + AIR_MASS_ELEVATION_OFFSET_DEG) ** AIR_MASS_POWER)
    beam_left = (math.exp(-(_rayleigh_depth(wavelength_um) + AEROSOL_DEPTH) * air_mass)
                 for wavelength_um in CHANNEL_WAVELENGTHS_UM)
    red, green, blue = (
        sine * (left + SCATTERED_LIGHT_THAT_COMES_DOWN * (1.0 - left)) for left in beam_left)
    return red, green, blue


def _rayleigh_depth(wavelength_um: float) -> float:
    return RAYLEIGH_DEPTH_AT_ONE_UM * wavelength_um**RAYLEIGH_WAVELENGTH_POWER


def _sky_glow_colour() -> Light:
    """The colour of the sky's own glow, which is the colour the air scatters: of luminance
    one."""
    scattered = [_rayleigh_depth(wavelength_um) for wavelength_um in CHANNEL_WAVELENGTHS_UM]
    luminance = sum(weight * channel
                    for weight, channel in zip(LUMINANCE_OF_RED_GREEN_BLUE, scattered, strict=False))
    red, green, blue = (channel / luminance for channel in scattered)
    return red, green, blue


_SKY_GLOW_COLOUR = _sky_glow_colour()
_TWILIGHT_FADES_TENFOLD_EVERY_DEG = CIVIL_DUSK_DEG / math.log10(CIVIL_DUSK_LUX / SUNSET_LUX)
