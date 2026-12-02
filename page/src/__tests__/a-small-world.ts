import type {ListedWorld, SettingsRecord, World, WorldRecord} from '../api';

export const PLANNED_HEIGHT_M = 400;

export const DEFAULT_SETTINGS: SettingsRecord = {
  camera: {
    field_of_view_deg: 60,
    tilt_down_from_horizontal_deg: 90,
    tilt_azimuth_deg: 0,
    roll_about_boresight_deg: 0,
    width_px: 640,
    height_px: 480,
  },
  flight: {off_route_m: 300, largest_roll_deg: 30, ground_around_the_view_m: null},
  imagery: {source: 'esri_wayback', release: 'older_than_current'},
  season: null,
  time: null,
  air: {visibility_km: null, fog: 0, rain: 0, cloud: 0},
  sensor: {blur_px: 0, noise_std: 2, exposure_jitter: 0.06, exposure_gain: 1},
};

const RECORD: WorldRecord = {
  name: 'small',
  route_sha256: '1a2b',
  ground_sha256: '3c4d',
  settings: {
    ...DEFAULT_SETTINGS,
    camera: {...DEFAULT_SETTINGS.camera, field_of_view_deg: 80},
    flight: {...DEFAULT_SETTINGS.flight, off_route_m: 250},
  },
  imagery: {
    source: 'esri_wayback',
    credit: 'Esri, Vantor, Earthstar Geographics, and the GIS User Community',
    release: 7110,
    published: '2022-11-02',
    taken: ['2017-05-05'],
    current_picture_taken: ['2022-02-28'],
    zoom: 16,
    tiles: 12,
    sharper: [],
  },
  terrain: {source: 'Terrarium', zoom: 12, tiles: 1},
  season: null,
  sun: null,
};

export const A_SMALL_WORLD: World = {
  name: 'small',
  record: RECORD,
  route: [
    [50.78, 30.1],
    [50.78, 30.104],
    [50.78, 30.14],
  ],
  length_m: 2813,
  bounds: {south: 50.77, west: 30.09, north: 50.79, east: 30.15},
};

export const SMALL_LISTED: ListedWorld = {name: 'small', record: RECORD};

export const ANOTHER_LISTED: ListedWorld = {
  name: 'another',
  record: {...RECORD, name: 'another'},
};

export const THE_SMALL_WORLD_IN_SUMMER: World = {
  ...A_SMALL_WORLD,
  record: {
    ...RECORD,
    settings: {...RECORD.settings, season: '2026-07-10'},
    season: {
      source: 'Sentinel-2 L2A true colour',
      asked: '2026-07-10',
      taken: '2026-07-18',
      pictures: ['S2C_35UQS_20260718_0_L2A'],
      sun_elevation_deg: 58.7,
      hidden_share: 0,
    },
  },
};

export const THE_SMALL_WORLD_AT_DUSK: World = {
  ...A_SMALL_WORLD,
  record: {
    ...RECORD,
    settings: {...RECORD.settings, time: '2026-07-10T19:15:00+00:00'},
    sun: {elevation_deg: 4.2, azimuth_deg: 301.5},
  },
};

export const THE_SMALL_WORLD_WITH_A_SOFT_SENSOR: World = {
  ...A_SMALL_WORLD,
  record: {
    ...RECORD,
    settings: {
      ...RECORD.settings,
      sensor: {
        blur_px: 1.5,
        noise_std: 6,
        exposure_jitter: 0.12,
        exposure_gain: 1,
      },
    },
  },
};

export const THE_SMALL_WORLD_SHARPER_WHERE_A_FRAME_IS_FINER: World = {
  ...A_SMALL_WORLD,
  record: {
    ...RECORD,
    imagery: {
      ...RECORD.imagery,
      sharper: [
        {zoom: 17, tiles: 12, seen_from_below_agl_m: 432},
        {zoom: 18, tiles: 9, seen_from_below_agl_m: 216},
      ],
    },
  },
};

export const THE_SMALL_WORLD_OVER_OUR_OWN_TILES: World = {
  ...A_SMALL_WORLD,
  record: {
    ...RECORD,
    settings: {
      ...RECORD.settings,
      imagery: {
        source: 'tile_server',
        address: 'https://tiles.example/{z}/{x}/{y}.png',
        credit: 'Our own survey',
        largest_zoom: 16,
      },
    },
    imagery: {
      source: 'tile_server',
      credit: 'Our own survey',
      address: 'https://tiles.example/{z}/{x}/{y}.png',
      zoom: 16,
      tiles: 12,
      sharper: [],
    },
  },
};
