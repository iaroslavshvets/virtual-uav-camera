"""World settings: everything a world is created with besides its route. They are read from a
JSON file of their own, in which every section and every setting may be left out for its
default.

Some settings decide the ground's pictures: the camera, how far off the route the aircraft
may fly and how far it rolls, the imagery (Esri World Imagery Wayback, or any tile server)
and the season. The rest are the world's
look: the moment it is lit at, the air and the sensor. Worlds that differ only in their look
share their ground's pictures.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal, cast
from urllib.parse import urlsplit

from .conditions import FrameConditions
from .world_folder import IMAGERY_ZOOM

ESRI_WAYBACK = "esri_wayback"
TILE_SERVER = "tile_server"
TILE_SERVER_SCHEMES = ("http", "https", "file")
ROWS_FROM_THE_NORTH, ROWS_FROM_THE_SOUTH = "{y}", "{-y}"
OLDER_THAN_CURRENT_RELEASE = "older_than_current"
CURRENT_RELEASE = "current"
DEFAULT_FIELD_OF_VIEW_DEG = 60.0
STRAIGHT_DOWN_DEG = 90.0
DEFAULT_FRAME_SIZE_PX = (640, 480)
DEFAULT_OFF_ROUTE_M = 300.0
DEFAULT_LARGEST_ROLL_DEG = 30.0
CLEAR_AIR = 0.0
SENSOR_S_OWN_BLUR_PX = 0.0
SENSOR_S_OWN_NOISE_STD = 2.0
SENSOR_S_OWN_EXPOSURE_JITTER = 0.06
UNCHANGED_EXPOSURE_GAIN = 1.0
HALF_TURN_DEG = 180.0
QUARTER_TURN_DEG = 90.0
A_WHOLE_SHARE = 1.0
SECTIONS = ("camera", "flight", "imagery", "season", "time", "air", "sensor")

ImageryRelease = Literal["older_than_current", "current"] | int
Record = dict[str, object]


@dataclass(frozen=True)
class CameraMount:
    """How the camera hangs under the aircraft. The field of view spans the shorter side of
    the frame; the tilt is how far below the horizon the camera looks, along the azimuth
    turned clockwise from the aircraft's nose; and the camera may be rolled about its own
    optical axis."""

    field_of_view_deg: float = DEFAULT_FIELD_OF_VIEW_DEG
    tilt_down_from_horizontal_deg: float = STRAIGHT_DOWN_DEG
    tilt_azimuth_body_deg: float = 0.0
    roll_about_boresight_deg: float = 0.0


@dataclass(frozen=True)
class CameraSettings:
    mount: CameraMount = field(default_factory=CameraMount)
    width_px: int = DEFAULT_FRAME_SIZE_PX[0]
    height_px: int = DEFAULT_FRAME_SIZE_PX[1]


@dataclass(frozen=True)
class FlightAllowance:
    """How far off its route the aircraft may fly, and the largest roll it flies with: the
    ground a world holds reaches as far as the camera's view can be taken by either, and
    around the ground point the camera looks at as far as ``ground_around_the_view_m``, or
    as far as the frame's corners see when that is not said."""

    off_route_m: float = DEFAULT_OFF_ROUTE_M
    largest_roll_deg: float = DEFAULT_LARGEST_ROLL_DEG
    ground_around_the_view_m: float | None = None


@dataclass(frozen=True)
class EsriWayback:
    """Imagery from a release of Esri World Imagery Wayback: by default the newest picture of
    the ground taken on another day than the current release's."""

    release: ImageryRelease = OLDER_THAN_CURRENT_RELEASE


@dataclass(frozen=True)
class TileServer:
    """Imagery from any server of Web Mercator map tiles 256 pixels a side, at an address
    that names the tile's zoom ``{z}``, column ``{x}`` and row: ``{y}`` counted from the
    north, or ``{-y}`` from the south as TMS counts it. A ``file://`` address reads tiles from
    a folder. ``credit`` is whom the imagery is credited to; the server holds tiles down to
    ``largest_zoom``, and a world holds sharper imagery down to that zoom."""

    address: str
    credit: str
    largest_zoom: int = IMAGERY_ZOOM


Imagery = EsriWayback | TileServer


@dataclass(frozen=True)
class Air:
    """The air between the ground and the camera: how far one sees through its haze (clear
    air when none is said), and fog, rain and cloud, each a share from none to all."""

    visibility_km: float | None = None
    fog: float = CLEAR_AIR
    rain: float = CLEAR_AIR
    cloud: float = CLEAR_AIR


@dataclass(frozen=True)
class Sensor:
    """What the camera itself does to the picture: a Gaussian blur ``blur_px`` wide in pixels
    of the frame, noise of ``noise_std`` levels of the 8-bit picture, an exposure that drifts
    within ``exposure_jitter`` of itself from frame to frame, and a gain on that exposure."""

    blur_px: float = SENSOR_S_OWN_BLUR_PX
    noise_std: float = SENSOR_S_OWN_NOISE_STD
    exposure_jitter: float = SENSOR_S_OWN_EXPOSURE_JITTER
    exposure_gain: float = UNCHANGED_EXPOSURE_GAIN


@dataclass(frozen=True)
class Look:
    """What a world's frames are drawn under: the sun of the moment ``time`` (the imagery's
    own light when there is none), the air and the sensor."""

    time: datetime | None = None
    air: Air = field(default_factory=Air)
    sensor: Sensor = field(default_factory=Sensor)

    def conditions(self) -> FrameConditions:
        """The conditions every frame is drawn under, but for where the sun stands."""
        conditions: FrameConditions = {
            "blur_px": self.sensor.blur_px, "noise_std": self.sensor.noise_std,
            "exposure_gain": self.sensor.exposure_gain, "fog": self.air.fog,
            "rain": self.air.rain, "cloud": self.air.cloud}
        if self.air.visibility_km is not None:
            conditions["visibility_km"] = self.air.visibility_km
        return conditions


@dataclass(frozen=True)
class WorldSettings:
    camera: CameraSettings = field(default_factory=CameraSettings)
    flight: FlightAllowance = field(default_factory=FlightAllowance)
    imagery: Imagery = field(default_factory=EsriWayback)
    season: date | None = None
    look: Look = field(default_factory=Look)

    @classmethod
    def read(cls, path: Path) -> WorldSettings:
        try:
            written = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as unreadable:
            raise ValueError(f"{path} is no JSON: {unreadable}") from unreadable
        return cls.from_record(written)

    @classmethod
    def from_record(cls, record: object) -> WorldSettings:
        settings = _section(record, "settings", SECTIONS)
        camera = _section(settings.get("camera", {}), "camera", (
            "field_of_view_deg", "tilt_down_from_horizontal_deg", "tilt_azimuth_deg",
            "roll_about_boresight_deg", "width_px", "height_px"))
        flight = _section(settings.get("flight", {}), "flight",
                          ("off_route_m", "largest_roll_deg", "ground_around_the_view_m"))
        air = _section(settings.get("air", {}), "air", ("visibility_km", "fog", "rain", "cloud"))
        sensor = _section(settings.get("sensor", {}), "sensor", (
            "blur_px", "noise_std", "exposure_jitter", "exposure_gain"))
        width_px = _whole(camera, "width_px", DEFAULT_FRAME_SIZE_PX[0])
        height_px = _whole(camera, "height_px", DEFAULT_FRAME_SIZE_PX[1])
        if height_px > width_px:
            raise ValueError(f"a frame is no taller than it is wide: {width_px} by {height_px}")
        visibility_km = air.get("visibility_km")
        return cls(
            camera=CameraSettings(
                CameraMount(
                    field_of_view_deg=_number(
                        camera, "field_of_view_deg", DEFAULT_FIELD_OF_VIEW_DEG,
                        above=0.0, below=HALF_TURN_DEG),
                    tilt_down_from_horizontal_deg=_number(
                        camera, "tilt_down_from_horizontal_deg", STRAIGHT_DOWN_DEG,
                        above=0.0, at_most=QUARTER_TURN_DEG),
                    tilt_azimuth_body_deg=_number(camera, "tilt_azimuth_deg", 0.0),
                    roll_about_boresight_deg=_number(camera, "roll_about_boresight_deg", 0.0)),
                width_px, height_px),
            flight=FlightAllowance(
                off_route_m=_number(flight, "off_route_m", DEFAULT_OFF_ROUTE_M, at_least=0.0),
                largest_roll_deg=_number(flight, "largest_roll_deg", DEFAULT_LARGEST_ROLL_DEG,
                                         at_least=0.0, below=QUARTER_TURN_DEG),
                ground_around_the_view_m=None if flight.get(
                    "ground_around_the_view_m") is None else _number(
                        flight, "ground_around_the_view_m", 0.0, above=0.0)),
            imagery=_imagery(settings.get("imagery", {})),
            season=_day(settings.get("season")),
            look=Look(
                time=_moment(settings.get("time")),
                air=Air(
                    visibility_km=None if visibility_km is None else _number(
                        air, "visibility_km", 0.0, above=0.0),
                    fog=_share(air, "fog"), rain=_share(air, "rain"),
                    cloud=_share(air, "cloud")),
                sensor=Sensor(
                    blur_px=_number(sensor, "blur_px", SENSOR_S_OWN_BLUR_PX, at_least=0.0),
                    noise_std=_number(sensor, "noise_std", SENSOR_S_OWN_NOISE_STD,
                                      at_least=0.0),
                    exposure_jitter=_number(sensor, "exposure_jitter",
                                            SENSOR_S_OWN_EXPOSURE_JITTER,
                                            at_least=0.0, below=A_WHOLE_SHARE),
                    exposure_gain=_number(sensor, "exposure_gain", UNCHANGED_EXPOSURE_GAIN,
                                          above=0.0))))

    def record(self) -> Record:
        """Every setting, as the settings file writes it."""
        mount = self.camera.mount
        air, sensor = self.look.air, self.look.sensor
        return {
            "camera": {
                "field_of_view_deg": mount.field_of_view_deg,
                "tilt_down_from_horizontal_deg": mount.tilt_down_from_horizontal_deg,
                "tilt_azimuth_deg": mount.tilt_azimuth_body_deg,
                "roll_about_boresight_deg": mount.roll_about_boresight_deg,
                "width_px": self.camera.width_px, "height_px": self.camera.height_px},
            "flight": {"off_route_m": self.flight.off_route_m,
                       "largest_roll_deg": self.flight.largest_roll_deg,
                       "ground_around_the_view_m": self.flight.ground_around_the_view_m},
            "imagery": _imagery_record(self.imagery),
            "season": None if self.season is None else self.season.isoformat(),
            "time": None if self.look.time is None else self.look.time.isoformat(),
            "air": {"visibility_km": air.visibility_km, "fog": air.fog, "rain": air.rain,
                    "cloud": air.cloud},
            "sensor": {"blur_px": sensor.blur_px, "noise_std": sensor.noise_std,
                       "exposure_jitter": sensor.exposure_jitter,
                       "exposure_gain": sensor.exposure_gain},
        }

    def ground_record(self) -> Record:
        """The settings that decide the ground's pictures."""
        whole = self.record()
        return {name: whole[name] for name in ("camera", "flight", "imagery", "season")}

    def with_look(self, look: Look) -> WorldSettings:
        return replace(self, look=look)


def _section(record: object, name: str, settings: tuple[str, ...]) -> Record:
    if not isinstance(record, dict):
        raise ValueError(f"{name} is a JSON object of settings")
    section = cast(Record, record)
    unknown = sorted(set(section) - set(settings))
    if unknown:
        raise ValueError(
            f"{name} holds no setting {', '.join(unknown)}: its settings are "
            f"{', '.join(settings)}")
    return section


def _number(section: Record, name: str, otherwise: float, *, above: float | None = None,
            at_least: float | None = None, below: float | None = None,
            at_most: float | None = None) -> float:
    value = section.get(name, otherwise)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ValueError(f"{name} is a number, not {value!r}")
    number = float(value)
    if ((above is not None and number <= above) or (at_least is not None and number < at_least)
            or (below is not None and number >= below)
            or (at_most is not None and number > at_most)):
        bounds = [f"above {above:g}" if above is not None else "",
                  f"at least {at_least:g}" if at_least is not None else "",
                  f"below {below:g}" if below is not None else "",
                  f"at most {at_most:g}" if at_most is not None else ""]
        raise ValueError(f"{name} is {' and '.join(bound for bound in bounds if bound)}, "
                         f"not {number:g}")
    return number


def _whole(section: Record, name: str, otherwise: int) -> int:
    value = section.get(name, otherwise)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} is a whole number of pixels above 0, not {value!r}")
    return value


def _share(section: Record, name: str) -> float:
    return _number(section, name, CLEAR_AIR, at_least=0.0, at_most=A_WHOLE_SHARE)


def _imagery(record: object) -> Imagery:
    if not isinstance(record, dict):
        raise ValueError("imagery is a JSON object of settings")
    asked = cast(Record, record)
    source = asked.get("source", ESRI_WAYBACK)
    if source == ESRI_WAYBACK:
        imagery = _section(asked, "imagery", ("source", "release"))
        return EsriWayback(_release(imagery.get("release", OLDER_THAN_CURRENT_RELEASE)))
    if source == TILE_SERVER:
        imagery = _section(asked, "imagery", ("source", "address", "credit", "largest_zoom"))
        largest_zoom = imagery.get("largest_zoom", IMAGERY_ZOOM)
        if (isinstance(largest_zoom, bool) or not isinstance(largest_zoom, int)
                or largest_zoom < IMAGERY_ZOOM):
            raise ValueError(
                f"largest_zoom is a whole zoom of at least {IMAGERY_ZOOM}, the zoom of a "
                f"world's own imagery, not {largest_zoom!r}")
        credit = imagery.get("credit")
        if not isinstance(credit, str) or not credit.strip():
            raise ValueError("a tile server's imagery names its credit: whom it is credited to")
        return TileServer(_tile_address(imagery.get("address")), credit, largest_zoom)
    raise ValueError(f"the imagery's source is {ESRI_WAYBACK!r} or {TILE_SERVER!r}, "
                     f"not {source!r}")


def _tile_address(value: object) -> str:
    example = "https://tiles.example/{z}/{x}/{y}.png"
    if not isinstance(value, str):
        raise ValueError(f"a tile server's address is a text, as {example}, not {value!r}")
    rows_named = (ROWS_FROM_THE_NORTH in value) + (ROWS_FROM_THE_SOUTH in value)
    if ("{z}" not in value or "{x}" not in value or rows_named != 1
            or urlsplit(value).scheme not in TILE_SERVER_SCHEMES):
        raise ValueError(
            f"a tile server's address is {', '.join(TILE_SERVER_SCHEMES)} and names the "
            f"tile's {{z}}, {{x}} and either {ROWS_FROM_THE_NORTH} or {ROWS_FROM_THE_SOUTH}, as "
            f"{example}, not {value!r}")
    return value


def _imagery_record(imagery: Imagery) -> Record:
    if isinstance(imagery, EsriWayback):
        return {"source": ESRI_WAYBACK, "release": imagery.release}
    return {"source": TILE_SERVER, "address": imagery.address, "credit": imagery.credit,
            "largest_zoom": imagery.largest_zoom}


def _release(value: object) -> ImageryRelease:
    if value == OLDER_THAN_CURRENT_RELEASE:
        return OLDER_THAN_CURRENT_RELEASE
    if value == CURRENT_RELEASE:
        return CURRENT_RELEASE
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise ValueError(
        f"the imagery's release is {OLDER_THAN_CURRENT_RELEASE!r}, {CURRENT_RELEASE!r} or a "
        f"release's number, not {value!r}")


def _day(value: object) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(cast(str, value))
    except (TypeError, ValueError) as unreadable:
        raise ValueError(
            f"the season is a day written as 2026-07-10, not {value!r}") from unreadable


def _moment(value: object) -> datetime | None:
    if value is None:
        return None
    try:
        moment = datetime.fromisoformat(cast(str, value))
    except (TypeError, ValueError) as unreadable:
        raise ValueError(
            f"the time is a moment written as 2026-07-10T14:30:00+00:00, not {value!r}"
        ) from unreadable
    if moment.tzinfo is None:
        raise ValueError(f"the time {value} needs its time zone, as 2026-07-10T14:30:00+00:00")
    return moment.astimezone(UTC)
