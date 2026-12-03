"""World settings: everything a world is created with besides its route, read from a JSON
file of their own, every one of them optional."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from virtual_uav_camera.settings import (
    CURRENT_RELEASE,
    OLDER_THAN_CURRENT_RELEASE,
    EsriWayback,
    TileServer,
    WorldSettings,
)

KYIV_SUMMER = timezone(timedelta(hours=3))
OWN_TILES = {"source": "tile_server", "address": "https://tiles.test/{z}/{x}/{y}.jpg",
             "credit": "Our own survey"}


def _read(tmp_path: Path, written: object) -> WorldSettings:
    file = tmp_path / "settings.json"
    file.write_text(json.dumps(written), encoding="utf-8")
    return WorldSettings.read(file)


def test_settings_that_name_nothing_are_a_nadir_camera_in_clear_air_of_the_imagery_s_own_light(
        tmp_path: Path) -> None:
    settings = _read(tmp_path, {})

    assert settings == WorldSettings()
    assert settings.camera.mount.field_of_view_deg == 60.0
    assert settings.camera.mount.tilt_down_from_horizontal_deg == 90.0
    assert (settings.camera.width_px, settings.camera.height_px) == (640, 480)
    assert settings.flight.off_route_m == 300.0
    assert settings.flight.largest_roll_deg == 30.0
    assert settings.flight.above_plan_m == 50.0
    assert settings.imagery == EsriWayback(OLDER_THAN_CURRENT_RELEASE)
    assert settings.season is None
    assert settings.look.time is None
    assert settings.look.air.visibility_km is None
    assert settings.look.sensor.noise_std == 2.0


def test_every_setting_is_read_from_its_section(tmp_path: Path) -> None:
    settings = _read(tmp_path, {
        "camera": {"field_of_view_deg": 80, "tilt_down_from_horizontal_deg": 60,
                   "tilt_azimuth_deg": 90, "roll_about_boresight_deg": 5,
                   "width_px": 800, "height_px": 600},
        "flight": {"off_route_m": 120, "largest_roll_deg": 45, "above_plan_m": 80},
        "imagery": {"release": 12345},
        "season": "2026-01-15",
        "time": "2026-07-10T14:30:00+03:00",
        "air": {"visibility_km": 8, "fog": 0.2, "rain": 0.1, "cloud": 0.5},
        "sensor": {"blur_px": 1.5, "noise_std": 3, "exposure_jitter": 0.02,
                   "exposure_gain": 1.2},
    })

    mount = settings.camera.mount
    assert (mount.field_of_view_deg, mount.tilt_down_from_horizontal_deg,
            mount.tilt_azimuth_body_deg, mount.roll_about_boresight_deg) == (80, 60, 90, 5)
    assert (settings.camera.width_px, settings.camera.height_px) == (800, 600)
    assert (settings.flight.off_route_m, settings.flight.largest_roll_deg,
            settings.flight.above_plan_m) == (120, 45, 80)
    assert settings.imagery == EsriWayback(12345)
    assert settings.season == date(2026, 1, 15)
    assert settings.look.time == datetime(2026, 7, 10, 14, 30, tzinfo=KYIV_SUMMER)
    air = settings.look.air
    assert (air.visibility_km, air.fog, air.rain, air.cloud) == (8, 0.2, 0.1, 0.5)
    sensor = settings.look.sensor
    assert (sensor.blur_px, sensor.noise_std, sensor.exposure_jitter,
            sensor.exposure_gain) == (1.5, 3, 0.02, 1.2)


def test_settings_written_down_are_read_back_as_they_were(tmp_path: Path) -> None:
    settings = _read(tmp_path, {
        "camera": {"field_of_view_deg": 80}, "flight": {"above_plan_m": 80},
        "imagery": {"release": CURRENT_RELEASE}, "season": "2026-01-15", "time": "2026-07-10T14:30:00+00:00",
        "air": {"visibility_km": 8}, "sensor": {"blur_px": 1.5}})

    assert WorldSettings.from_record(json.loads(json.dumps(settings.record()))) == settings


def test_the_record_names_every_setting_so_a_world_says_all_it_was_created_with() -> None:
    record = WorldSettings().record()

    assert set(record) == {"camera", "flight", "imagery", "season", "time", "air", "sensor"}
    assert record["season"] is None and record["time"] is None
    assert record["imagery"] == {"source": "esri_wayback", "release": OLDER_THAN_CURRENT_RELEASE}


def test_imagery_of_a_tile_server_is_read_with_its_address_its_credit_and_its_largest_zoom(
        tmp_path: Path) -> None:
    settings = _read(tmp_path, {"imagery": OWN_TILES | {"largest_zoom": 18}})

    assert settings.imagery == TileServer(
        "https://tiles.test/{z}/{x}/{y}.jpg", "Our own survey", largest_zoom=18)
    assert WorldSettings.from_record(json.loads(json.dumps(settings.record()))) == settings


def test_a_tile_server_holds_no_imagery_sharper_than_a_world_s_own_unless_it_says_so(
        tmp_path: Path) -> None:
    settings = _read(tmp_path, {"imagery": OWN_TILES})

    assert settings.record()["imagery"] == OWN_TILES | {"largest_zoom": 16}


def test_another_imagery_source_is_imagery_of_other_ground() -> None:
    assert (WorldSettings.from_record({"imagery": OWN_TILES}).ground_record()
            != WorldSettings().ground_record())


def test_only_the_settings_that_decide_the_ground_s_pictures_are_the_ground_s() -> None:
    plain = WorldSettings()
    another_look = WorldSettings.from_record(
        {"air": {"fog": 0.5}, "sensor": {"blur_px": 2}, "time": "2026-07-10T14:30:00+00:00"})
    another_season = WorldSettings.from_record({"season": "2026-01-15"})
    another_camera = WorldSettings.from_record({"camera": {"field_of_view_deg": 80}})

    assert another_look.ground_record() == plain.ground_record()
    assert another_look.record() != plain.record()
    assert another_season.ground_record() != plain.ground_record()
    assert another_camera.ground_record() != plain.ground_record()


def test_a_look_can_be_put_on_settings_leaving_the_ground_as_it_was() -> None:
    settings = WorldSettings.from_record({"season": "2026-01-15"})
    foggy = WorldSettings.from_record({"air": {"fog": 0.5}})

    looked = settings.with_look(foggy.look)

    assert looked.look == foggy.look
    assert looked.ground_record() == settings.ground_record()


@pytest.mark.parametrize("written, refused_for", [
    ({"camera": {"field_of_vew_deg": 80}}, "field_of_vew_deg"),
    ({"lens": {}}, "lens"),
    ({"camera": {"field_of_view_deg": "wide"}}, "field_of_view_deg"),
    ({"camera": {"field_of_view_deg": 180}}, "field_of_view_deg"),
    ({"camera": {"tilt_down_from_horizontal_deg": 0}}, "tilt_down_from_horizontal_deg"),
    ({"camera": {"width_px": 480, "height_px": 640}}, "taller"),
    ({"camera": {"width_px": 640.5}}, "width_px"),
    ({"flight": {"off_route_m": -1}}, "off_route_m"),
    ({"flight": {"largest_roll_deg": 90}}, "largest_roll_deg"),
    ({"flight": {"above_plan_m": -1}}, "above_plan_m"),
    ({"flight": {"ground_around_the_view_m": 175}}, "ground_around_the_view_m"),
    ({"imagery": {"release": "newest"}}, "release"),
    ({"imagery": {"source": "bing"}}, "source"),
    ({"imagery": OWN_TILES | {"release": "current"}}, "release"),
    ({"imagery": {"source": "tile_server", "credit": "ours"}}, "address"),
    ({"imagery": OWN_TILES | {"address": "https://tiles.test/{z}/{x}.png"}}, "address"),
    ({"imagery": OWN_TILES | {"address": "ftp://tiles.test/{z}/{x}/{y}.png"}}, "address"),
    ({"imagery": {key: value for key, value in OWN_TILES.items() if key != "credit"}},
     "credit"),
    ({"imagery": OWN_TILES | {"credit": " "}}, "credit"),
    ({"imagery": OWN_TILES | {"largest_zoom": 15}}, "largest_zoom"),
    ({"season": "midsummer"}, "season"),
    ({"time": "2026-07-10T14:30:00"}, "time zone"),
    ({"air": {"fog": 1.5}}, "fog"),
    ({"air": {"visibility_km": 0}}, "visibility_km"),
    ({"sensor": {"exposure_jitter": 1}}, "exposure_jitter"),
    ({"sensor": {"exposure_gain": 0}}, "exposure_gain"),
    ({"camera": True}, "camera"),
    ([], "settings"),
])
def test_a_setting_that_is_no_setting_is_refused_by_its_name(
        tmp_path: Path, written: object, refused_for: str) -> None:
    with pytest.raises(ValueError, match=refused_for):
        _read(tmp_path, written)


def test_a_settings_file_that_is_no_json_is_refused(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text("{camera", encoding="utf-8")

    with pytest.raises(ValueError, match=str(file)):
        WorldSettings.read(file)


def test_a_moment_in_any_time_zone_is_the_same_moment() -> None:
    settings = WorldSettings.from_record({"time": "2026-07-10T14:30:00+03:00"})

    assert settings.look.time == datetime(2026, 7, 10, 11, 30, tzinfo=UTC)
