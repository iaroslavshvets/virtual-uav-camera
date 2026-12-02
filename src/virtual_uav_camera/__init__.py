"""A camera for simulated UAV flights: the frames a camera hung under the aircraft would see,
drawn from dated aerial imagery and terrain of the ground along a route.

A world is created once for a route (a QGC WPL 110 waypoints file) and its settings, and then
drawn from any pose: one frame at a time (``camera_over``), live for a flight in progress
(``LiveCamera``), or served as a video stream (``served_camera_over``).
"""
from __future__ import annotations

from importlib.metadata import version

from .downloads import KeptDownloads, default_downloads_folder
from .drawing import WorldCamera, camera_over
from .live_camera import ArrivedPose, ExposedFrame, FramesOfAFlight, LiveCamera, NewestPose, Poses
from .live_flight import LiveViewOnThePage
from .mavlink_poses import PosesOverMavlink
from .pose import AircraftPose, Pose
from .pose_lines import PosesSaidInLines
from .served_camera import ServedCamera, served_camera_over
from .settings import (
    Air,
    CameraMount,
    CameraSettings,
    EsriWayback,
    FlightAllowance,
    Look,
    Sensor,
    TileServer,
    WorldSettings,
)
from .web import TheInternet, Web
from .world import CreatedWorld, create_world, settings_of, world_name, world_record

__version__ = version("virtual-uav-camera")

__all__ = [
    "Air",
    "AircraftPose",
    "ArrivedPose",
    "CameraMount",
    "CameraSettings",
    "CreatedWorld",
    "EsriWayback",
    "ExposedFrame",
    "FlightAllowance",
    "FramesOfAFlight",
    "KeptDownloads",
    "LiveCamera",
    "LiveViewOnThePage",
    "Look",
    "NewestPose",
    "Pose",
    "Poses",
    "PosesOverMavlink",
    "PosesSaidInLines",
    "Sensor",
    "ServedCamera",
    "TheInternet",
    "TileServer",
    "Web",
    "WorldCamera",
    "WorldSettings",
    "__version__",
    "camera_over",
    "create_world",
    "default_downloads_folder",
    "served_camera_over",
    "settings_of",
    "world_name",
    "world_record",
]
