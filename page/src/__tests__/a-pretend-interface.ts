import {vi} from 'vitest';
import type {Creation, ListedWorld, LookRecord, Pose} from '../api';
import {A_SMALL_WORLD, DEFAULT_SETTINGS, PLANNED_HEIGHT_M} from './a-small-world';

export type Asked = {address: string; method: string; body: unknown};

type Answer = {
  status?: number;
  body?: unknown;
  picture?: Blob;
  headers?: Record<string, string>;
};

export type FrameOfAFlight = {pose: Pose | null; world: string | null};

type Served = {
  worlds?: ListedWorld[];
  creations?: Creation[];
  flight?: FrameOfAFlight[];
  refusal?: {status: number; error: string};
};

const A_CREATION = 'a-creation';
const ACCEPTED = 202;
const ROUTE_STARTS_AT = {latitudeDeg: 50.78, longitudeDeg: 30.1};
const ROUTE_RUNS_EAST_DEG = 0.04;
const HEADING_EAST_DEG = 90;
const NO_CONTENT = 204;
const NO_FRAME_COMES_FOR_MS = 20;
export const THE_SUN_AT_ANY_MOMENT = {elevation_deg: 34.4, azimuth_deg: 212.6};

export function askedIn(address: string): URLSearchParams {
  return new URLSearchParams(address.split('?')[1]);
}

export function lookAskedIn(asked: URLSearchParams | undefined): LookRecord {
  return JSON.parse(asked?.get('look') ?? 'null');
}

function poseAskedFor(address: string): Pose {
  const asked = askedIn(address);
  return {
    latitude_deg: ROUTE_STARTS_AT.latitudeDeg,
    longitude_deg:
      ROUTE_STARTS_AT.longitudeDeg +
      ROUTE_RUNS_EAST_DEG * Number(asked.get('along')),
    agl_m: Number(asked.get('agl_m') ?? PLANNED_HEIGHT_M),
    yaw_deg: HEADING_EAST_DEG + Number(asked.get('turned_deg')),
    roll_deg: Number(asked.get('roll_deg')),
    pitch_deg: Number(asked.get('pitch_deg')),
  };
}

function frameOfTheFlight(flight: FrameOfAFlight[], sent: number): Answer {
  const frame = flight[sent];
  if (frame === undefined) {
    return {status: NO_CONTENT};
  }
  return {
    picture: new Blob(['a frame of a flight'], {type: 'image/jpeg'}),
    headers: {
      'X-Frame-Number': String(sent + 1),
      ...(frame.pose && {'X-Camera-Pose': JSON.stringify(frame.pose)}),
      ...(frame.world && {'X-Camera-World': frame.world}),
    },
  };
}

function answerTo(served: Served, creations: Creation[], asked: Asked): Answer {
  const path = asked.address.split('?')[0] ?? '';
  if (served.refusal) {
    return {status: served.refusal.status, body: {error: served.refusal.error}};
  }
  if (asked.method === 'POST') {
    return {
      status: ACCEPTED,
      body: {creation: A_CREATION, world: creations[0]?.world},
    };
  }
  if (path === '/api/settings') {
    return {body: DEFAULT_SETTINGS};
  }
  if (path === '/api/worlds') {
    return {body: {worlds: served.worlds ?? []}};
  }
  if (path.endsWith('/frame.jpg')) {
    return {
      picture: new Blob(['a frame'], {type: 'image/jpeg'}),
      headers: {
        'X-Camera-Pose': JSON.stringify(poseAskedFor(asked.address)),
        ...(lookAskedIn(askedIn(asked.address))?.time && {
          'X-Camera-Sun': JSON.stringify(THE_SUN_AT_ANY_MOMENT),
        }),
      },
    };
  }
  if (path.startsWith('/api/creations/')) {
    return {body: creations.length > 1 ? creations.shift() : creations[0]};
  }
  return {body: A_SMALL_WORLD};
}

export function aPretendInterface(served: Served = {}): Asked[] {
  const everythingAsked: Asked[] = [];
  const creations = [...(served.creations ?? [])];
  let framesOfTheFlightSent = 0;
  vi.stubGlobal(
    'fetch',
    async (address: string, request?: RequestInit): Promise<Response> => {
      const asked = {
        address,
        method: request?.method ?? 'GET',
        body: request?.body ? JSON.parse(String(request.body)) : null,
      };
      everythingAsked.push(asked);
      let answer: Answer;
      if (address.startsWith('/api/live/frame.jpg')) {
        answer = frameOfTheFlight(served.flight ?? [], framesOfTheFlightSent);
        framesOfTheFlightSent += 1;
        if (answer.status === NO_CONTENT) {
          await new Promise(resolve =>
            setTimeout(resolve, NO_FRAME_COMES_FOR_MS),
          );
        }
      } else {
        answer = answerTo(served, creations, asked);
      }
      const body =
        answer.status === NO_CONTENT
          ? null
          : (answer.picture ?? JSON.stringify(answer.body));
      return new Response(body, {
        status: answer.status ?? 200,
        ...(answer.headers && {headers: answer.headers}),
      });
    },
  );
  return everythingAsked;
}

export function creationsStarted(everythingAsked: Asked[]): Asked[] {
  return everythingAsked.filter(asked => asked.method === 'POST');
}

export function framesAsked(everythingAsked: Asked[]): URLSearchParams[] {
  return everythingAsked
    .filter(asked => asked.address.includes('/frame.jpg'))
    .map(asked => askedIn(asked.address));
}
