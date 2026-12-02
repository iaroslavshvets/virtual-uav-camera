"""A camera device: a flight's frames written into a loopback camera device (``v4l2loopback``
on Linux), so that a program which only opens a camera device reads them as it reads a
camera. ffmpeg copies the frames in as the JPEG pictures they are; this needs ffmpeg and is
the one part of the application that does.
"""
from __future__ import annotations

import contextlib
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from typing import IO

FFMPEG = ("ffmpeg",)
# The rate ffmpeg is told the pictures come at. They are copied in as they arrive, whatever
# their rate; this is a common camera's.
DEVICE_FRAMES_A_SECOND = 30
FFMPEG_STOPPED_WITHIN_S = 2.0
MOST_OF_WHAT_FFMPEG_SAID_BYTES = 2000


def copies_into_the_device(device: str, ffmpeg: Sequence[str] = FFMPEG) -> list[str]:
    """The ffmpeg command that copies MJPEG pictures from its standard input into ``device``."""
    return [*ffmpeg, "-loglevel", "error", "-f", "mjpeg", "-framerate",
            str(DEVICE_FRAMES_A_SECOND), "-i", "-", "-c:v", "copy", "-f", "v4l2", device]


def _to_standard_error(what: str) -> None:
    print(f"virtual-uav-camera: {what}", file=sys.stderr, flush=True)


class CameraDevice:
    """A loopback camera device shown a flight's frames. A device that takes no frames (it
    is not there, it may not be written, ffmpeg cannot write one) is said once, with what
    ffmpeg said of it, and is shown nothing more."""

    def __init__(self, device: str, *, ffmpeg: Sequence[str] = FFMPEG,
                 said: Callable[[str], None] = _to_standard_error) -> None:
        self._device = device
        self._say = said
        self._what_ffmpeg_said: IO[bytes] = tempfile.TemporaryFile()
        try:
            self._ffmpeg: subprocess.Popen[bytes] | None = subprocess.Popen(
                copies_into_the_device(device, ffmpeg), stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=self._what_ffmpeg_said)
        except FileNotFoundError as not_installed:
            self._what_ffmpeg_said.close()
            raise ValueError(
                f"writing a camera device needs ffmpeg, and {ffmpeg[0]} is not installed"
            ) from not_installed

    def show(self, jpeg: bytes) -> None:
        ffmpeg = self._ffmpeg
        if ffmpeg is None or ffmpeg.stdin is None:
            return
        try:
            ffmpeg.stdin.write(jpeg)
            ffmpeg.stdin.flush()
        except OSError:
            self._stop()
            self._say(f"{self._device} takes no frames: {self._what_was_said()}")

    def close(self) -> None:
        self._stop()
        self._what_ffmpeg_said.close()

    def _stop(self) -> None:
        ffmpeg, self._ffmpeg = self._ffmpeg, None
        if ffmpeg is None:
            return
        if ffmpeg.stdin is not None:
            with contextlib.suppress(OSError):
                ffmpeg.stdin.close()
        try:
            ffmpeg.wait(FFMPEG_STOPPED_WITHIN_S)
        except subprocess.TimeoutExpired:
            ffmpeg.kill()
            ffmpeg.wait()

    def _what_was_said(self) -> str:
        self._what_ffmpeg_said.seek(0)
        said = self._what_ffmpeg_said.read(MOST_OF_WHAT_FFMPEG_SAID_BYTES)
        return said.decode("utf-8", errors="replace").strip() or "ffmpeg stopped and said nothing"
