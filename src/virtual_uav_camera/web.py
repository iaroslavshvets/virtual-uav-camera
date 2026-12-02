"""The web as the camera uses it: an address in, the bytes it serves out."""
from __future__ import annotations

import time
import urllib.error
import urllib.request
from typing import Protocol

FETCH_TIMEOUT_S = 60.0
FETCH_ATTEMPTS = 4
WAIT_BEFORE_ANOTHER_ATTEMPT_S = 2.0
CLIENT_NAME = "virtual-uav-camera (+https://github.com/iaroslavshvets/virtual-uav-camera)"


class Web(Protocol):
    def fetched(self, address: str) -> bytes: ...

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        """The bytes of what the address serves from ``first_byte`` to ``last_byte``, both
        counted from 0 and both fetched."""
        ...


class TheInternet:
    """Fetches over HTTP, again after a pause when the far end fails to answer."""

    def fetched(self, address: str) -> bytes:
        return self._answered(address, {})

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        return self._answered(address, {"Range": f"bytes={first_byte}-{last_byte}"})

    @staticmethod
    def _answered(address: str, asking: dict[str, str]) -> bytes:
        request = urllib.request.Request(
            address, headers={"User-Agent": CLIENT_NAME, **asking})
        for attempt in range(1, FETCH_ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_S) as response:
                    return bytes(response.read())
            except urllib.error.HTTPError as refusal:
                raise LookupError(f"{address}: HTTP {refusal.code}") from refusal
            except (urllib.error.URLError, TimeoutError) as failure:
                if attempt == FETCH_ATTEMPTS:
                    raise LookupError(f"{address}: {failure}") from failure
                time.sleep(WAIT_BEFORE_ANOTHER_ATTEMPT_S * attempt)
        raise AssertionError("every attempt returns or raises")
