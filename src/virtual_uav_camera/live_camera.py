"""The live camera: the camera of a flight in progress. Poses arrive as the aircraft flies, and
each read gives the frame of the newest one, exposed when that pose arrived.

Whoever flies the aircraft brings its poses: a simulator's truth, a log played back, a test.
The camera asks only for the newest, as a real camera's one-frame buffer holds the latest
exposure, so a slow reader sees fewer frames and never an old pose shown as new.
"""
from __future__ import annotations

import threading
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

from .arrays import UInt8Array
from .conditions import FrameConditions
from .drawing import conditions_under, pinhole_camera
from .pose import AircraftPose
from .settings import CameraSettings, Sensor
from .synthetic_camera import SatReader, Terrain, WorldImagery
from .terrain_tiles import terrain_tiles_of
from .world import route_points_of, settings_of

# Past this side the imagery has no more detail to give: a wider frame is drawn at it and
# enlarged.
RENDER_SIDE_LIMIT_PX = 1024


@dataclass(frozen=True)
class ArrivedPose:
    """A pose and the moment it arrived, on the clock of whoever brought it: the camera's
    exposure."""

    pose: AircraftPose
    arrived_s: float


class Poses(Protocol):
    """Where a flight's poses arrive."""

    def newest_pose(self, timeout_s: float) -> ArrivedPose | None:
        """The newest pose that arrived since the last one handed out, waited for up to
        ``timeout_s``; none when none came. The poses that arrived before it are dropped."""
        ...

    def close(self) -> None: ...


class NewestPose:
    """A camera's one-frame buffer, holding poses: whoever flies the aircraft says each pose
    as it ``arrived``, from any thread, and the camera takes the newest. A pose is handed out
    once, and the ones a newer one overtook are dropped."""

    def __init__(self) -> None:
        self._arrival = threading.Condition()
        self._newest: ArrivedPose | None = None
        self._handed_out: ArrivedPose | None = None
        self._closed = False

    def arrived(self, pose: AircraftPose, arrived_s: float) -> None:
        with self._arrival:
            self._newest = ArrivedPose(pose, arrived_s)
            self._arrival.notify_all()

    def newest_pose(self, timeout_s: float) -> ArrivedPose | None:
        with self._arrival:
            self._arrival.wait_for(
                lambda: self._closed or self._one_arrived_since_the_last_handed_out(),
                timeout=timeout_s)
            if self._closed or not self._one_arrived_since_the_last_handed_out():
                return None
            self._handed_out = self._newest
            return self._handed_out

    def close(self) -> None:
        with self._arrival:
            self._closed = True
            self._arrival.notify_all()

    def _one_arrived_since_the_last_handed_out(self) -> bool:
        return self._newest is not None and self._newest is not self._handed_out


@dataclass(frozen=True)
class ExposedFrame:
    """A frame, the pose it was drawn from and the moment that pose arrived."""

    rgb: UInt8Array
    pose: AircraftPose
    exposed_s: float


class LiveCamera:
    """The camera mounted as ``camera`` says over ``imagery`` and the relief of ``terrain``,
    drawing its frames through ``sensor`` under ``conditions`` for a flight in progress. The
    mount's field of view spans the frame's shorter side. A frame is never held up for
    sharper imagery to be cut: it shows the imagery's own until that is there."""

    def __init__(self, imagery: SatReader, camera: CameraSettings, *,
                 terrain: Terrain | None = None, sensor: Sensor | None = None,
                 conditions: FrameConditions | None = None, seed: int = 0) -> None:
        self._size_px = (camera.width_px, camera.height_px)
        drawn_width_px = min(camera.width_px, RENDER_SIDE_LIMIT_PX)
        self._conditions: FrameConditions = conditions or {}
        self._camera = pinhole_camera(
            imagery, camera, sensor or Sensor(), width_px=drawn_width_px,
            height_px=round(drawn_width_px * camera.height_px / camera.width_px),
            terrain=terrain, seed=seed, never_waits_for_sharper_ground=True)

    @classmethod
    def over(cls, world: Path, *, seed: int = 0) -> LiveCamera:
        """The live camera of the world in ``world``, under the world's look."""
        settings = settings_of(world)
        return cls(WorldImagery(world), settings.camera, terrain=terrain_tiles_of(world),
                   sensor=settings.look.sensor,
                   conditions=conditions_under(settings.look, route_points_of(world)[0]),
                   seed=seed)

    def frame(self, pose: AircraftPose) -> UInt8Array:
        """The frame the camera sees from ``pose``, at the size asked for."""
        import cv2

        picture = self._camera.frame(pose, self._conditions)
        if picture.shape[1] == self._size_px[0]:
            return picture
        return cast(UInt8Array, cv2.resize(
            picture, self._size_px, interpolation=cv2.INTER_LINEAR))

    def following(self, poses: Poses, pose_timeout_s: float) -> FramesOfAFlight:
        """The frames of the flight whose ``poses`` arrive there, each waited for up to
        ``pose_timeout_s``."""
        return FramesOfAFlight(self, poses, pose_timeout_s)


class FramesOfAFlight:
    """Each frame is the newest pose drawn. The next pose is drawn on a thread of its own
    while the reader has this frame, as a sensor exposes the next frame while the last one is
    read out, so a frame costs the longer of the two steps rather than both."""

    def __init__(self, camera: LiveCamera, poses: Poses, pose_timeout_s: float) -> None:
        self._camera = camera
        self._poses = poses
        self._pose_timeout_s = pose_timeout_s
        self._closed = False
        self._closing = threading.Lock()
        self._drawer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="live-camera")
        self._next: Future[ExposedFrame | None] | None = None

    def read(self) -> ExposedFrame | None:
        """The frame of the newest pose; none when no pose came in time, or once closed,
        from whatever thread it was closed."""
        with self._closing:
            if self._closed:
                return None
            being_drawn = self._next
        try:
            frame = (being_drawn.result() if being_drawn is not None
                     else self._newest_pose_drawn())
        except CancelledError:
            return None
        with self._closing:
            if self._closed:
                return None
            self._next = self._drawer.submit(self._newest_pose_drawn)
        return frame

    def close(self) -> None:
        with self._closing:
            self._closed = True
        self._poses.close()
        self._drawer.shutdown(wait=True, cancel_futures=True)

    def _newest_pose_drawn(self) -> ExposedFrame | None:
        arrived = self._poses.newest_pose(self._pose_timeout_s)
        if arrived is None:
            return None
        return ExposedFrame(self._camera.frame(arrived.pose), arrived.pose, arrived.arrived_s)
