"""The live camera of a camera world served as a video stream: poses go in as lines of JSON,
over UDP or standard input, and the frames come out as MJPEG over HTTP, which a program that
reads a camera opens on any machine.

Each part of the stream is one frame as a JPEG picture, with the pose it was drawn from and
the moment that pose arrived in headers beside it.
"""
from __future__ import annotations

import json
import socket
import sys
import threading
import time
import urllib.parse
from collections.abc import Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast, override

from .arrays import UInt8Array
from .camera_device import FFMPEG, CameraDevice
from .live_camera import FramesOfAFlight, LiveCamera, Poses
from .live_flight import JPEG_KIND, LiveFlight, LiveFrame, LiveViewOnThePage
from .mavlink_poses import PosesOverMavlink
from .pose import POSE_HEADER, pose_on_the_wire
from .pose_lines import PosesSaidInLines, lines_of_datagrams
from .terrain_tiles import TerrainMslAt, terrain_tiles_of
from .world_folder import WORLD_FILE

STREAM_PATH = "/camera.mjpg"
EXPOSED_HEADER = "X-Camera-Exposed"
PART_BOUNDARY = "frame"
THIS_MACHINE = "127.0.0.1"
DEFAULT_PORT = 8770
DEFAULT_POSES_AT = "udp://127.0.0.1:8771"
STANDARD_INPUT = "-"
POSES_OVER_UDP = "udp"
POSES_OVER_MAVLINK = "mavlink:"
JPEG_QUALITY = 90
POSE_WAITED_FOR_S = 1.0
FRAME_WAITED_FOR_S = 1.0
LAST_FRAME_DRAWN_WITHIN_S = 5.0


def served_camera_over(
    world: Path, *, poses_at: str = DEFAULT_POSES_AT, host: str = THIS_MACHINE,
    port: int = DEFAULT_PORT, device: str | None = None, ffmpeg: Sequence[str] = FFMPEG,
    live_view: str | None = None,
) -> ServedCamera:
    """The camera of the world, drawing under the world's look, following the poses said at
    ``poses_at`` and served at ``host`` and ``port``; written into the camera device
    ``device`` as well, through ``ffmpeg``, when one is named; and shown on the page of the
    web interface at ``live_view`` when one is named."""
    if not (world / WORLD_FILE).is_file():
        raise ValueError(f"{world} is no world: it holds no {WORLD_FILE}")
    terrain = terrain_tiles_of(world)
    camera = LiveCamera.over(world)
    page = None if live_view is None else LiveViewOnThePage(live_view, world=world)
    shown_on = None
    try:
        shown_on = None if device is None else CameraDevice(device, ffmpeg=ffmpeg)
        poses, said_at = _poses_said_at(
            poses_at, None if terrain is None else terrain.elevation_m_at)
    except (OSError, ValueError):
        _closed(shown_on, page)
        raise
    try:
        return ServedCamera(
            camera.following(poses, POSE_WAITED_FOR_S), said_at, host, port, shown_on, page)
    except OSError:
        poses.close()
        _closed(shown_on, page)
        raise


def _closed(device: CameraDevice | None, page: LiveViewOnThePage | None) -> None:
    if device is not None:
        device.close()
    if page is not None:
        page.close()


def _poses_said_at(
    poses_at: str, ground_msl_at: TerrainMslAt | None,
) -> tuple[Poses, str]:
    """The poses said at an address, and that address as it is in use: a UDP port asked for
    as any free one is the port that was bound."""
    if poses_at == STANDARD_INPUT:
        return PosesSaidInLines(sys.stdin, ground_msl_at), "standard input"
    if poses_at.startswith(POSES_OVER_MAVLINK):
        if ground_msl_at is None:
            raise ValueError(
                "poses over MAVLink say a height above sea level, which is taken above the "
                "world's terrain: this world has none")
        return (PosesOverMavlink.connect(
            poses_at.removeprefix(POSES_OVER_MAVLINK), ground_msl_at, now_fn=time.time),
            poses_at)
    address = urllib.parse.urlsplit(poses_at)
    if address.scheme != POSES_OVER_UDP or address.hostname is None or address.port is None:
        raise ValueError(
            f"poses are said as lines of JSON at udp://HOST:PORT or on standard input "
            f"({STANDARD_INPUT}), or read over MAVLink at {POSES_OVER_MAVLINK}ENDPOINT, "
            f"not at {poses_at}")
    listening = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        listening.bind((address.hostname, address.port))
    except OSError:
        listening.close()
        raise
    bound_host, bound_port = cast(tuple[str, int], listening.getsockname())
    return (PosesSaidInLines(lines_of_datagrams(listening), ground_msl_at,
                             closes=listening.close),
            f"{POSES_OVER_UDP}://{bound_host}:{bound_port}")


class ServedCamera:
    """A flight's frames served as MJPEG over HTTP until it is closed, and shown on a camera
    device and on the web interface's page as well when it is given them. ``address`` is the
    stream's, and ``poses_at`` says where the poses it follows are said."""

    def __init__(self, frames: FramesOfAFlight, poses_at: str, host: str = THIS_MACHINE,
                 port: int = DEFAULT_PORT, device: CameraDevice | None = None,
                 page: LiveViewOnThePage | None = None) -> None:
        self._frames = frames
        self._device = device
        self._page = page
        self._newest = LiveFlight()
        self._closing = threading.Event()
        self._server = ThreadingHTTPServer(
            (host, port), _handler_of(self._newest, self._closing))
        self._server.daemon_threads = True
        self.port = int(self._server.server_address[1])
        self.address = f"http://{host}:{self.port}{STREAM_PATH}"
        self.poses_at = poses_at
        self._drawing = threading.Thread(
            target=self._keep_the_newest_frame, name="served-camera", daemon=True)
        self._drawing.start()

    def serve_until_stopped(self) -> None:
        self._server.serve_forever()

    def close(self) -> None:
        self._closing.set()
        self._server.shutdown()
        self._server.server_close()
        self._frames.close()
        self._drawing.join(LAST_FRAME_DRAWN_WITHIN_S)
        _closed(self._device, self._page)

    def _keep_the_newest_frame(self) -> None:
        while not self._closing.is_set():
            exposed = self._frames.read()
            if exposed is not None:
                picture = _jpeg(exposed.rgb)
                self._newest.take(picture, exposed.pose, None, exposed.exposed_s)
                if self._device is not None:
                    self._device.show(picture)
                if self._page is not None:
                    self._page.show(picture, exposed.pose)


def _jpeg(picture: UInt8Array) -> bytes:
    import cv2

    encoded, data = cv2.imencode(
        ".jpg", cv2.cvtColor(picture, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not encoded:
        raise ValueError("the frame could not be written")
    return cast(UInt8Array, data).tobytes()


def _part_of_the_stream(frame: LiveFrame) -> bytes:
    headers = [f"--{PART_BOUNDARY}", f"Content-Type: {JPEG_KIND}",
               f"Content-Length: {len(frame.picture)}"]
    if frame.pose is not None:
        headers.append(f"{POSE_HEADER}: {pose_on_the_wire(frame.pose)}")
    if frame.exposed_s is not None:
        headers.append(f"{EXPOSED_HEADER}: {frame.exposed_s!r}")
    return "\r\n".join((*headers, "", "")).encode() + frame.picture + b"\r\n"


def _handler_of(newest: LiveFlight, closing: threading.Event) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        @override
        def log_message(self, format: str, *args: object) -> None:
            """Requests are not written to the terminal the camera was started from."""

        def do_GET(self) -> None:
            if urllib.parse.urlsplit(self.path).path != STREAM_PATH:
                refusal = json.dumps(
                    {"error": f"the camera's stream is at {STREAM_PATH}"}).encode()
                self.send_response(HTTPStatus.NOT_FOUND)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(refusal)))
                self.end_headers()
                self.wfile.write(refusal)
                return
            self.send_response(HTTPStatus.OK)
            self.send_header(
                "Content-Type", f"multipart/x-mixed-replace; boundary={PART_BOUNDARY}")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            held: int | None = None
            while not closing.is_set():
                frame = newest.frame_other_than(held, FRAME_WAITED_FOR_S)
                if frame is None:
                    continue
                held = frame.number
                try:
                    self.wfile.write(_part_of_the_stream(frame))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    return

    return Handler
