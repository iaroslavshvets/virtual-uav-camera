"""Minimal stub for pymavlink.dialects.v10.ardupilotmega.

The encoder surface is the same application-facing protocol used by the v20 dialect;
the runtime module differs in the wire header it packs (0xFE rather than 0xFD).
"""
from __future__ import annotations

from typing import Any

from pymavlink.mavutil import MAVLinkMessage

class MAVLink:
    def __init__(self, *args: Any, **kwargs: Any) -> None: ...
    def encode(self, *args: Any, **kwargs: Any) -> Any: ...
    def parse_char(self, c: bytes) -> Any: ...
    def command_long_encode(self, *args: Any, **kwargs: Any) -> MAVLinkMessage: ...
