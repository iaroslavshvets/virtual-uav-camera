"""Downloads kept on disk: what the web served once is read from the disk ever after, so a
world created again, or another world over the same ground, fetches nothing it fetched
before."""
from __future__ import annotations

from pathlib import Path

import pytest

from virtual_uav_camera.downloads import KeptDownloads, default_downloads_folder

ADDRESS = "https://tiles.test/16/1/2.png"


class CountingWeb:
    def __init__(self) -> None:
        self.fetches: list[str] = []
        self.failing: set[str] = set()

    def fetched(self, address: str) -> bytes:
        self.fetches.append(address)
        if address in self.failing:
            raise LookupError(f"{address}: HTTP 404")
        return f"served {address}".encode()

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        self.fetches.append(f"{address} {first_byte}-{last_byte}")
        return f"served {address} {first_byte}-{last_byte}".encode()


def test_what_was_fetched_once_is_read_from_the_disk_after(tmp_path: Path) -> None:
    web = CountingWeb()

    first = KeptDownloads(web, tmp_path).fetched(ADDRESS)
    again = KeptDownloads(web, tmp_path).fetched(ADDRESS)

    assert first == again == f"served {ADDRESS}".encode()
    assert web.fetches == [ADDRESS]


def test_parts_of_a_file_are_kept_each_by_its_own_bytes(tmp_path: Path) -> None:
    web = CountingWeb()
    kept = KeptDownloads(web, tmp_path)

    head = kept.fetched_part(ADDRESS, 0, 99)
    tail = kept.fetched_part(ADDRESS, 100, 199)

    assert (kept.fetched_part(ADDRESS, 0, 99), kept.fetched_part(ADDRESS, 100, 199)) == (
        head, tail)
    assert head != tail
    assert len(web.fetches) == 2


def test_what_the_web_refused_is_not_kept(tmp_path: Path) -> None:
    web = CountingWeb()
    web.failing.add(ADDRESS)
    kept = KeptDownloads(web, tmp_path)

    with pytest.raises(LookupError):
        kept.fetched(ADDRESS)
    web.failing.clear()

    assert kept.fetched(ADDRESS) == f"served {ADDRESS}".encode()
    assert web.fetches == [ADDRESS, ADDRESS]


def test_downloads_are_kept_in_the_user_s_cache_folder_unless_another_is_named(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    assert default_downloads_folder() == tmp_path / "cache" / "virtual-uav-camera" / "downloads"

    monkeypatch.delenv("XDG_CACHE_HOME")
    assert default_downloads_folder() == (
        Path.home() / ".cache" / "virtual-uav-camera" / "downloads")
