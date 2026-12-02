"""Where the sun stands over a place at a moment, by the equations of NOAA's solar
calculator (after Meeus), good to a few hundredths of a degree. The air's bending of its
light near the horizon is left out."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime

from .conditions import FrameConditions

DAYS_A_JULIAN_CENTURY = 36_525.0
SECONDS_A_DAY = 86_400.0
MINUTES_A_DAY = 1_440.0
MINUTES_A_DEGREE_OF_LONGITUDE = 4.0
J2000 = datetime(2000, 1, 1, 12, tzinfo=UTC)
HALF_TURN_DEG = 180.0
FULL_TURN_DEG = 360.0
SUN_HEADER = "X-Camera-Sun"


@dataclass(frozen=True)
class Sun:
    """The sun's height above the horizon and its bearing clockwise from north."""

    elevation_deg: float
    azimuth_deg: float

    @classmethod
    def over(cls, latitude_deg: float, longitude_deg: float, moment: datetime) -> Sun:
        if moment.tzinfo is None:
            raise ValueError("the sun's place is asked for a moment with its time zone")
        centuries = (moment - J2000).total_seconds() / SECONDS_A_DAY / DAYS_A_JULIAN_CENTURY
        mean_longitude = math.radians(
            (280.46646 + centuries * (36000.76983 + 0.0003032 * centuries)) % FULL_TURN_DEG)
        mean_anomaly = math.radians(
            357.52911 + centuries * (35999.05029 - 0.0001537 * centuries))
        eccentricity = 0.016708634 - centuries * (0.000042037 + 0.0000001267 * centuries)
        equation_of_centre = math.radians(
            math.sin(mean_anomaly) * (1.914602 - centuries * (0.004817 + 0.000014 * centuries))
            + math.sin(2.0 * mean_anomaly) * (0.019993 - 0.000101 * centuries)
            + math.sin(3.0 * mean_anomaly) * 0.000289)
        moon_s_node = math.radians(125.04 - 1934.136 * centuries)
        apparent_longitude = (mean_longitude + equation_of_centre
                              - math.radians(0.00569 + 0.00478 * math.sin(moon_s_node)))
        obliquity = math.radians(
            23.0 + (26.0 + (21.448 - centuries * (
                46.815 + centuries * (0.00059 - centuries * 0.001813))) / 60.0) / 60.0
            + 0.00256 * math.cos(moon_s_node))
        declination = math.asin(math.sin(obliquity) * math.sin(apparent_longitude))
        half_obliquity = math.tan(obliquity / 2.0) ** 2
        equation_of_time_min = MINUTES_A_DEGREE_OF_LONGITUDE * math.degrees(
            half_obliquity * math.sin(2.0 * mean_longitude)
            - 2.0 * eccentricity * math.sin(mean_anomaly)
            + 4.0 * eccentricity * half_obliquity * math.sin(mean_anomaly)
            * math.cos(2.0 * mean_longitude)
            - 0.5 * half_obliquity**2 * math.sin(4.0 * mean_longitude)
            - 1.25 * eccentricity**2 * math.sin(2.0 * mean_anomaly))
        of_the_day = moment.astimezone(UTC)
        minutes_of_the_day = (of_the_day.hour * 60.0 + of_the_day.minute
                              + (of_the_day.second + of_the_day.microsecond / 1e6) / 60.0)
        solar_time_min = (minutes_of_the_day + equation_of_time_min
                          + MINUTES_A_DEGREE_OF_LONGITUDE * longitude_deg) % MINUTES_A_DAY
        hour_angle = math.radians(
            solar_time_min / MINUTES_A_DEGREE_OF_LONGITUDE - HALF_TURN_DEG)
        latitude = math.radians(latitude_deg)
        sine_of_elevation = (math.sin(latitude) * math.sin(declination)
                             + math.cos(latitude) * math.cos(declination)
                             * math.cos(hour_angle))
        azimuth = math.atan2(
            -math.sin(hour_angle) * math.cos(declination),
            math.cos(latitude) * math.sin(declination)
            - math.sin(latitude) * math.cos(declination) * math.cos(hour_angle))
        return cls(math.degrees(math.asin(max(-1.0, min(1.0, sine_of_elevation)))),
                   math.degrees(azimuth) % FULL_TURN_DEG)

    @classmethod
    def over_at(cls, latitude_deg: float, longitude_deg: float, written_moment: str) -> Sun:
        """The sun over the place at a moment written as ISO 8601 with its time zone, as
        2026-07-10T14:30:00+00:00."""
        try:
            moment = datetime.fromisoformat(written_moment)
        except ValueError as unreadable:
            raise ValueError(
                f"{written_moment} is no moment: write it as 2026-07-10T14:30:00+00:00"
            ) from unreadable
        return cls.over(latitude_deg, longitude_deg, moment)

    def conditions(self) -> FrameConditions:
        """What a frame lit by this sun is drawn under."""
        return {"sun_elevation_deg": self.elevation_deg, "sun_azimuth_deg": self.azimuth_deg}

    def on_the_wire(self) -> str:
        """The sun as one line of text, for a header beside the frame it lit."""
        return json.dumps(
            {"elevation_deg": self.elevation_deg, "azimuth_deg": self.azimuth_deg})
