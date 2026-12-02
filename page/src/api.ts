import type {Flight} from './settings';
import {HEIGHT_AS_PLANNED} from './settings';

export const FRAME_SIZE_PX = {width: 640, height: 480};
const POSE_HEADER = 'X-Camera-Pose';
const SUN_HEADER = 'X-Camera-Sun';
const WORLD_HEADER = 'X-Camera-World';
const FRAME_NUMBER_HEADER = 'X-Frame-Number';
const NO_CONTENT = 204;

export type ImageryRelease = 'older_than_current' | 'current' | number;

export type ImagerySettings =
  | {source: 'esri_wayback'; release: ImageryRelease}
  | {source: 'tile_server'; address: string; credit: string; largest_zoom: number};

export type CameraRecord = {
  field_of_view_deg: number;
  tilt_down_from_horizontal_deg: number;
  tilt_azimuth_deg: number;
  roll_about_boresight_deg: number;
  width_px: number;
  height_px: number;
};

export type AirRecord = {
  visibility_km: number | null;
  fog: number;
  rain: number;
  cloud: number;
};

export type SensorRecord = {
  blur_px: number;
  noise_std: number;
  exposure_jitter: number;
  exposure_gain: number;
};

export type LookRecord = {
  time: string | null;
  air: AirRecord;
  sensor: SensorRecord;
};

export type SettingsRecord = LookRecord & {
  camera: CameraRecord;
  flight: {
    off_route_m: number;
    largest_roll_deg: number;
    ground_around_the_view_m: number | null;
  };
  imagery: ImagerySettings;
  season: string | null;
};

export type SharperImagery = {
  zoom: number;
  tiles: number;
  seen_from_below_agl_m: number;
};

export type Season = {
  source: string;
  asked: string;
  taken: string;
  pictures: string[];
  sun_elevation_deg: number;
  hidden_share: number;
};

export type Sun = {elevation_deg: number; azimuth_deg: number};

export type WorldRecord = {
  name: string;
  route_sha256: string;
  ground_sha256: string;
  settings: SettingsRecord;
  imagery: {
    source: ImagerySettings['source'];
    credit: string;
    zoom: number;
    tiles: number;
    sharper: SharperImagery[];
    address?: string;
    release?: number;
    published?: string;
    taken?: string[];
    current_picture_taken?: string[];
  };
  terrain: {source: string; zoom: number; tiles: number};
  season: Season | null;
  sun: Sun | null;
};

export type ListedWorld = {name: string; record: WorldRecord};

export type Place = [latitudeDeg: number, longitudeDeg: number];

export type Bounds = {south: number; west: number; north: number; east: number};

export type World = {
  name: string;
  record: WorldRecord;
  route: Place[];
  length_m: number;
  bounds: Bounds;
};

export type Pose = {
  latitude_deg: number;
  longitude_deg: number;
  agl_m: number;
  yaw_deg: number;
  roll_deg: number;
  pitch_deg: number;
};

export type Creation = {
  world: string;
  state: 'creating' | 'created' | 'failed';
  said: string;
  error: string | null;
};

export type DrawnFrame = {picture: Blob; pose: Pose; sun: Sun | null};

export type LiveFrame = {
  number: number;
  picture: Blob;
  pose: Pose | null;
  world: string | null;
};

export function reasonOf(failure: unknown): string {
  return failure instanceof Error ? failure.message : String(failure);
}

async function accepted(answer: Response): Promise<Response> {
  if (!answer.ok) {
    throw new Error((await answer.json()).error);
  }
  return answer;
}

async function bodyOf<Body>(answer: Response): Promise<Body> {
  return (await accepted(answer)).json();
}

function sentBeside<Sent>(answer: Response, header: string): Sent | null {
  const sent = answer.headers.get(header);
  return sent === null ? null : JSON.parse(sent);
}

function worldAddress(name: string): string {
  return `/api/worlds/${encodeURIComponent(name)}`;
}

function posted(body: unknown): RequestInit {
  return {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body),
  };
}

export async function defaultSettings(): Promise<SettingsRecord> {
  return bodyOf<SettingsRecord>(await fetch('/api/settings'));
}

export async function listedWorlds(): Promise<ListedWorld[]> {
  const listed = await bodyOf<{worlds: ListedWorld[]}>(
    await fetch('/api/worlds'),
  );
  return listed.worlds;
}

export async function describedWorld(name: string): Promise<World> {
  return bodyOf<World>(await fetch(worldAddress(name)));
}

export function overviewAddress(name: string): string {
  return `${worldAddress(name)}/overview.jpg`;
}

export function frameAddress(
  name: string,
  flight: Flight,
  look: LookRecord,
): string {
  const asked = new URLSearchParams({
    along: String(flight.along),
    turned_deg: String(flight.turnedDeg),
    roll_deg: String(flight.rollDeg),
    pitch_deg: String(flight.pitchDeg),
    width: String(FRAME_SIZE_PX.width),
    height: String(FRAME_SIZE_PX.height),
    look: JSON.stringify(look),
  });
  if (flight.heightM !== HEIGHT_AS_PLANNED) {
    asked.set('agl_m', String(flight.heightM));
  }
  return `${worldAddress(name)}/frame.jpg?${asked}`;
}

export async function drawnFrame(
  address: string,
  signal: AbortSignal,
): Promise<DrawnFrame> {
  const answer = await accepted(await fetch(address, {signal}));
  const pose = sentBeside<Pose>(answer, POSE_HEADER);
  if (pose === null) {
    throw new Error('the frame came without its pose');
  }
  return {
    picture: await answer.blob(),
    pose,
    sun: sentBeside<Sun>(answer, SUN_HEADER),
  };
}

export async function liveFrameOtherThan(
  held: number | null,
  waitS: number,
  signal: AbortSignal,
): Promise<LiveFrame | null> {
  const asked = new URLSearchParams({wait_s: String(waitS)});
  if (held !== null) {
    asked.set('after', String(held));
  }
  const answer = await accepted(
    await fetch(`/api/live/frame.jpg?${asked}`, {signal}),
  );
  if (answer.status === NO_CONTENT) {
    return null;
  }
  return {
    number: Number(answer.headers.get(FRAME_NUMBER_HEADER)),
    picture: await answer.blob(),
    pose: sentBeside<Pose>(answer, POSE_HEADER),
    world: answer.headers.get(WORLD_HEADER),
  };
}

type Started = {creation: string; world: string};

export async function startedCreation(
  route: string,
  settings: SettingsRecord,
): Promise<string> {
  const started = await bodyOf<Started>(
    await fetch('/api/creations', posted({route, settings})),
  );
  return started.creation;
}

export async function startedCreationLike(
  world: string,
  look: LookRecord,
): Promise<string> {
  const started = await bodyOf<Started>(
    await fetch(`${worldAddress(world)}/creations`, posted({look})),
  );
  return started.creation;
}

export async function creationSoFar(identity: string): Promise<Creation> {
  return bodyOf<Creation>(
    await fetch(`/api/creations/${encodeURIComponent(identity)}`),
  );
}
