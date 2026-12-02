"""Downloads kept on disk, one file for each address (and each part of one) the web served,
named by the address's SHA-256. What the web refused is not kept."""
from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

from .web import Web

APPLICATION_FOLDER = "virtual-uav-camera"
DOWNLOADS_FOLDER = "downloads"
CACHE_HOME_VARIABLE = "XDG_CACHE_HOME"
SPREAD_OVER_FOLDERS_BY_CHARACTERS = 2


def default_downloads_folder() -> Path:
    """The user's cache folder for this application's downloads."""
    cache_home = os.environ.get(CACHE_HOME_VARIABLE)
    cache = Path(cache_home) if cache_home else Path.home() / ".cache"
    return cache / APPLICATION_FOLDER / DOWNLOADS_FOLDER


class KeptDownloads:
    """The web, as far as it has been asked before, read from ``folder``."""

    def __init__(self, web: Web, folder: Path) -> None:
        self._web = web
        self._folder = folder

    def fetched(self, address: str) -> bytes:
        kept = self._file_of(address)
        if kept.is_file():
            return kept.read_bytes()
        return self._kept(kept, self._web.fetched(address))

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        kept = self._file_of(f"{address}#bytes={first_byte}-{last_byte}")
        if kept.is_file():
            return kept.read_bytes()
        return self._kept(kept, self._web.fetched_part(address, first_byte, last_byte))

    def _file_of(self, address: str) -> Path:
        name = hashlib.sha256(address.encode("utf-8")).hexdigest()
        return self._folder / name[:SPREAD_OVER_FOLDERS_BY_CHARACTERS] / name

    @staticmethod
    def _kept(file: Path, served: bytes) -> bytes:
        """Write the file whole or not at all, so a download cut short is never read back."""
        file.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as being_written:
            being_written.write(served)
        Path(being_written.name).replace(file)
        return served
