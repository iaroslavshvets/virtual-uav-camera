"""A flight's camera shown live on the page: the frames a flying camera sends to the
interface, the newest of them kept for whoever watches, and the view the camera sends them
through."""
from __future__ import annotations

import logging
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .pose import POSE_HEADER, AircraftPose, pose_on_the_wire
from .world import world_record

LOGGER = logging.getLogger(__name__)

LIVE_FRAMES_PATH = "/api/live/frames"
NEWEST_LIVE_FRAME_PATH = "/api/live/frame.jpg"
WORLD_HEADER = "X-Camera-World"
FRAME_NUMBER_HEADER = "X-Frame-Number"
JPEG_KIND = "image/jpeg"
JPEG_OPENS_WITH = b"\xff\xd8"
LARGEST_FRAME_BYTES = 8_000_000
LONGEST_WAIT_S = 10.0
FRAME_SENT_WITHIN_S = 1.0
VIEW_CLOSED_WITHIN_S = 2.0


@dataclass(frozen=True)
class LiveFrame:
    """One frame of a flight's camera: its picture, the pose it was drawn from and the
    moment that pose arrived when the camera knows them, and the name of the world it draws
    when it draws one."""

    number: int
    picture: bytes
    pose: AircraftPose | None
    world: str | None
    exposed_s: float | None = None


class LiveFlight:
    """The newest frame a flight's camera sent, kept for whoever watches the flight."""

    def __init__(self) -> None:
        self._newest: LiveFrame | None = None
        self._arrived = threading.Condition()

    def take(self, picture: bytes, pose: AircraftPose | None, world: str | None,
             exposed_s: float | None = None) -> None:
        if not picture.startswith(JPEG_OPENS_WITH):
            raise ValueError("a frame is a JPEG picture")
        with self._arrived:
            number = 1 if self._newest is None else self._newest.number + 1
            self._newest = LiveFrame(number, picture, pose, world, exposed_s)
            self._arrived.notify_all()

    def frame_other_than(self, held: int | None, wait_s: float) -> LiveFrame | None:
        """The newest frame, as soon as it is not the frame numbered ``held``; None when no
        other frame came within ``wait_s``."""
        with self._arrived:
            self._arrived.wait_for(
                lambda: self._newest is not None and self._newest.number != held,
                min(wait_s, LONGEST_WAIT_S))
            newest = self._newest
            return newest if newest is not None and newest.number != held else None


def live_frames_address(interface_address: str) -> str:
    """Where a camera sends its frames, at the interface served at ``interface_address``."""
    address = urllib.parse.urlsplit(interface_address)
    if address.scheme != "http" or not address.netloc:
        raise ValueError(
            "a view on the page goes to the interface's address, http://HOST:PORT, "
            f"not {interface_address!r}")
    return f"http://{address.netloc}{LIVE_FRAMES_PATH}"


class LiveViewOnThePage:
    """Shows a camera's frames on the interface's page. ``show`` never waits and never
    raises: the newest frame is sent on a thread of its own, and a frame shown while the one
    before is on its way replaces whatever waits, so the page lags by no more than one frame
    and the camera by nothing."""

    def __init__(
        self,
        interface_address: str,
        *,
        world: Path | None = None,
    ) -> None:
        self._frames_address = live_frames_address(interface_address)
        self._world_header = {} if world is None else {
            WORLD_HEADER: str(world_record(world)["name"])}
        self._frame_waiting: tuple[bytes, AircraftPose | None] | None = None
        self._closed = False
        self._changed = threading.Condition()
        self._interface_answers = True
        self._sender = threading.Thread(
            target=self._send_frames, name="live-view-on-the-page", daemon=True)
        self._sender.start()

    def show(self, mjpeg_frame: bytes, pose: AircraftPose | None) -> None:
        with self._changed:
            self._frame_waiting = (mjpeg_frame, pose)
            self._changed.notify()

    def close(self) -> None:
        with self._changed:
            self._closed = True
            self._changed.notify()
        self._sender.join(VIEW_CLOSED_WITHIN_S)

    def _send_frames(self) -> None:
        while (waiting := self._next_frame()) is not None:
            picture, pose = waiting
            try:
                self._send(picture, pose)
            except (OSError, ValueError) as failure:
                if self._interface_answers:
                    LOGGER.warning(
                        "the live view on the page at %s shows nothing: %s",
                        self._frames_address, failure)
                self._interface_answers = False
            else:
                self._interface_answers = True

    def _send(self, picture: bytes, pose: AircraftPose | None) -> None:
        headers = {"Content-Type": JPEG_KIND, **self._world_header}
        if pose is not None:
            headers[POSE_HEADER] = pose_on_the_wire(pose)
        request = urllib.request.Request(self._frames_address, data=picture, headers=headers)
        with urllib.request.urlopen(request, timeout=FRAME_SENT_WITHIN_S):
            pass

    def _next_frame(self) -> tuple[bytes, AircraftPose | None] | None:
        with self._changed:
            self._changed.wait_for(lambda: self._closed or self._frame_waiting is not None)
            if self._closed:
                return None
            waiting, self._frame_waiting = self._frame_waiting, None
            return waiting
