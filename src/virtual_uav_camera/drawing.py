"""Drawing a world: the camera its settings describe, hung over its imagery and terrain, and
the frames that camera draws under the world's look."""
from __future__ import annotations

import math
from pathlib import Path

from .arrays import UInt8Array
from .conditions import FrameConditions
from .pose import AircraftPose
from .route import RoutePoint
from .settings import CameraSettings, Look, Sensor
from .sun import Sun
from .synthetic_camera import SatReader, SyntheticPinholeCamera, Terrain, WorldImagery
from .terrain_tiles import terrain_tiles_of
from .world import route_points_of, settings_of


def fov_across_the_frame_width_deg(fov_deg: float, width_px: int, height_px: int) -> float:
    """The field of view spans the shorter side of the frame; with square pixels the field of
    view across the frame's width follows from it."""
    return math.degrees(2.0 * math.atan(
        math.tan(math.radians(fov_deg / 2.0)) * width_px / min(width_px, height_px)))


def conditions_under(look: Look, launch: RoutePoint) -> FrameConditions:
    """What every frame of a look is drawn under, the sun standing where it stood over the
    route's launch at the look's moment."""
    conditions = look.conditions()
    if look.time is not None:
        conditions.update(
            Sun.over(launch.latitude_deg, launch.longitude_deg, look.time).conditions())
    return conditions


def pinhole_camera(imagery: SatReader, camera: CameraSettings, sensor: Sensor, *,
                   width_px: int, height_px: int, terrain: Terrain | None = None,
                   seed: int = 0, never_waits_for_sharper_ground: bool = False,
                   ) -> SyntheticPinholeCamera:
    """The camera mounted as ``camera`` says, over ``imagery`` and the relief of ``terrain``,
    drawing frames ``width_px`` by ``height_px`` through ``sensor``."""
    if height_px > width_px:
        raise ValueError(f"a frame is no taller than it is wide: {width_px} by {height_px}")
    mount = camera.mount
    return SyntheticPinholeCamera(
        imagery,
        hfov_deg=fov_across_the_frame_width_deg(mount.field_of_view_deg, width_px, height_px),
        out_px=width_px, out_height_px=height_px, seed=seed,
        blur_px=sensor.blur_px, noise_std=sensor.noise_std,
        exposure_jitter=sensor.exposure_jitter,
        tilt_down_from_horizontal_deg=mount.tilt_down_from_horizontal_deg,
        tilt_azimuth_body_deg=mount.tilt_azimuth_body_deg,
        roll_about_boresight_deg=mount.roll_about_boresight_deg,
        terrain=terrain, never_waits_for_sharper_ground=never_waits_for_sharper_ground)


class WorldCamera:
    """The camera of a world, drawing every frame under one look."""

    def __init__(self, camera: SyntheticPinholeCamera, conditions: FrameConditions) -> None:
        self._camera = camera
        self.conditions = conditions

    @property
    def width_px(self) -> int:
        return self._camera.out_width

    @property
    def height_px(self) -> int:
        return self._camera.out_height

    @property
    def terrain(self) -> Terrain | None:
        return self._camera.terrain

    def frame(self, pose: AircraftPose) -> UInt8Array:
        """The (height, width, 3) RGB frame the camera sees from ``pose``."""
        return self._camera.frame(pose, self.conditions)


def camera_over(world: Path, *, look: Look | None = None, width_px: int | None = None,
                height_px: int | None = None, seed: int = 0,
                exposure_jitter: float | None = None) -> WorldCamera:
    """The camera of the world in ``world``, drawing its imagery over the relief of its
    terrain under the world's look, or under ``look`` when one is given, at the frame size of
    its settings unless another is asked for. Its exposure drifts from frame to frame within
    the look's sensor's jitter, or within ``exposure_jitter`` when that is given."""
    settings = settings_of(world)
    look = look or settings.look
    sensor = look.sensor if exposure_jitter is None else Sensor(
        look.sensor.blur_px, look.sensor.noise_std, exposure_jitter, look.sensor.exposure_gain)
    camera = pinhole_camera(
        WorldImagery(world), settings.camera, sensor,
        width_px=width_px or settings.camera.width_px,
        height_px=height_px or settings.camera.height_px,
        terrain=terrain_tiles_of(world), seed=seed)
    return WorldCamera(camera, conditions_under(look, route_points_of(world)[0]))
