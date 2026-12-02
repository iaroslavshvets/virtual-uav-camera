"""Dated imagery: the past releases of the world imagery, and the newest of them that holds
a picture of a place taken on another day than the current release's."""
from __future__ import annotations

from datetime import date

import pytest

from virtual_uav_camera.dated_imagery import DatedImagery, NoOtherPicture
from virtual_uav_camera.map_tiles import MapTile

from .a_pretend_web import IMAGERY_ZOOM, RELEASES, PretendWeb

A_PLACE = (50.78, 30.11)
ANOTHER_PLACE = (50.78, 30.20)
THE_CURRENT_PICTURE = 3


def test_the_releases_are_listed_from_the_oldest_to_the_current_one() -> None:
    releases = DatedImagery(PretendWeb()).releases()

    assert [release.number for release in releases] == [10, 20, 30, 40, 50]
    assert releases[0].published == date(2014, 2, 20)
    assert releases[-1].published == date(2024, 3, 28)


def test_a_release_says_when_its_picture_of_a_place_was_taken() -> None:
    imagery = DatedImagery(PretendWeb())

    assert imagery.taken(imagery.release(30), *A_PLACE) == date(2017, 5, 5)
    assert imagery.taken(imagery.release(50), *A_PLACE) == date(2022, 2, 28)


def test_the_other_picture_is_the_newest_release_s_taken_on_another_day_than_the_current_one_s(
        ) -> None:
    chosen = DatedImagery(PretendWeb()).newest_release_with_another_picture_of([A_PLACE])

    assert chosen.number == 30, "releases 40 and 50 hold the current picture"


def test_a_release_that_only_drew_the_current_picture_anew_does_not_hold_another() -> None:
    web = PretendWeb()
    imagery = DatedImagery(web)
    place = MapTile.holding(*A_PLACE, IMAGERY_ZOOM)

    assert imagery.picture(imagery.release(40), place) != imagery.picture(
        imagery.release(50), place), "the two releases serve different bytes of one picture"
    assert imagery.newest_release_with_another_picture_of([A_PLACE]).number == 30


def test_the_other_picture_differs_from_the_current_one_at_every_place_asked_about() -> None:
    web = PretendWeb()
    web.hold_at(*ANOTHER_PLACE, {30: THE_CURRENT_PICTURE})

    chosen = DatedImagery(web).newest_release_with_another_picture_of([A_PLACE, ANOTHER_PLACE])

    assert chosen.number == 20, "at the other place release 30 already holds the current picture"


def test_a_place_that_has_only_ever_had_one_picture_does_not_hold_the_choice_back() -> None:
    web = PretendWeb()
    web.hold_at(*ANOTHER_PLACE, {number: THE_CURRENT_PICTURE for number in RELEASES})

    chosen = DatedImagery(web).newest_release_with_another_picture_of([A_PLACE, ANOTHER_PLACE])

    assert chosen.number == 30


def test_ground_that_has_only_ever_had_one_picture_has_no_other() -> None:
    web = PretendWeb()
    web.hold_at(*A_PLACE, {number: THE_CURRENT_PICTURE for number in RELEASES})

    with pytest.raises(NoOtherPicture):
        DatedImagery(web).newest_release_with_another_picture_of([A_PLACE])


def test_a_release_is_found_by_its_number() -> None:
    assert DatedImagery(PretendWeb()).release(20).published == date(2017, 5, 31)
    with pytest.raises(ValueError):
        DatedImagery(PretendWeb()).release(21)


def test_a_release_says_whether_it_holds_every_map_tile_of_a_block() -> None:
    imagery = DatedImagery(PretendWeb(sharpest_zoom=17))
    release = imagery.release(30)

    assert imagery.holds_every_tile_of(release, MapTile.holding(*A_PLACE, 17), side_tiles=4)
    assert not imagery.holds_every_tile_of(release, MapTile.holding(*A_PLACE, 18), side_tiles=4)


def test_a_release_s_picture_is_fetched_at_any_zoom_it_holds() -> None:
    imagery = DatedImagery(PretendWeb(sharpest_zoom=17))

    assert imagery.picture(imagery.release(30), MapTile.holding(*A_PLACE, 17))
