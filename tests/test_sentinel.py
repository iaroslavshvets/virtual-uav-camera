"""Sentinel-2's pictures of a stretch of ground, as their catalogue lists them."""
from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from virtual_uav_camera.places import GroundBounds
from virtual_uav_camera.sentinel import Sentinel2, SentinelPicture

from .a_pretend_sentinel import PretendPicture, PretendSentinel

GROUND = GroundBounds(south_deg=50.72, west_deg=30.05, north_deg=50.85, east_deg=30.20)


def _taken(day: int, name: str | None = None) -> PretendPicture:
    return PretendPicture(name or f"picture-of-july-{day}",
                          datetime(2026, 7, day, 9, 16, 10, tzinfo=UTC), b"", b"",
                          sun_elevation_deg=58.7)


def test_the_pictures_taken_between_two_days_are_listed() -> None:
    web = PretendSentinel(_taken(1), _taken(8), _taken(13), _taken(20))

    pictures = Sentinel2(web).pictures_of(GROUND, date(2026, 7, 8), date(2026, 7, 13))

    assert pictures == [
        SentinelPicture(
            name=f"picture-of-july-{day}",
            taken=datetime(2026, 7, day, 9, 16, 10, tzinfo=UTC),
            sun_elevation_deg=58.7,
            true_colour_address=f"https://pictures.test/picture-of-july-{day}/TCI.tif",
            classification_address=f"https://pictures.test/picture-of-july-{day}/SCL.tif")
        for day in (8, 13)]


def test_the_catalogue_is_asked_for_the_ground_and_the_whole_of_both_days() -> None:
    web = PretendSentinel()

    Sentinel2(web).pictures_of(GROUND, date(2026, 7, 8), date(2026, 7, 13))

    asked = web.searched[0]
    assert asked["collections"] == "sentinel-2-l2a"
    assert asked["bbox"] == "30.05,50.72,30.2,50.85"
    assert asked["datetime"] == "2026-07-08T00:00:00+00:00/2026-07-13T23:59:59+00:00"


def test_a_list_that_comes_in_pages_is_read_to_its_end() -> None:
    web = PretendSentinel(*(_taken(day) for day in range(1, 8)), a_page=3)

    pictures = Sentinel2(web).pictures_of(GROUND, date(2026, 7, 1), date(2026, 7, 31))

    assert [picture.taken.day for picture in pictures] == [1, 2, 3, 4, 5, 6, 7]


class _CatalogueThatListsHalfAPicture:
    def fetched(self, address: str) -> bytes:
        return b'{"features": [{"id": "half", "properties": {}, "assets": {}}]}'

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        raise AssertionError(address)


def test_a_picture_the_catalogue_does_not_describe_is_refused() -> None:
    with pytest.raises(LookupError, match="does not describe"):
        Sentinel2(_CatalogueThatListsHalfAPicture()).pictures_of(
            GROUND, date(2026, 7, 1), date(2026, 7, 31))
