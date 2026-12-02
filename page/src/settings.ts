import type {LookRecord, WorldRecord} from './api';

export const HEIGHT_AS_PLANNED = null;
export const CLEAR_AIR = null;
export const THE_IMAGERY_S_OWN_LIGHT = null;
export const MIDDAY_UTC_HOUR = 12;
const MINUTES_AN_HOUR = 60;
const DIGITS_OF_A_CLOCK = 2;
const LETTERS_OF_A_DAY = 'yyyy-mm-dd'.length;
const METRES_PER_KILOMETRE = 1000;
const WHOLE_KILOMETRES_FROM_KM = 10;
const PER_CENT = 100;

export type VisibilityKm = number | typeof CLEAR_AIR;

export type MomentOfADay = {day: string; utcHour: number};
export type TimeOfDay = MomentOfADay | typeof THE_IMAGERY_S_OWN_LIGHT;

export type Flight = {
  along: number;
  heightM: number | typeof HEIGHT_AS_PLANNED;
  turnedDeg: number;
  rollDeg: number;
  pitchDeg: number;
};

export const FLIGHT_AT_ITS_PLANNED_START: Flight = {
  along: 0,
  heightM: HEIGHT_AS_PLANNED,
  turnedDeg: 0,
  rollDeg: 0,
  pitchDeg: 0,
};

export type Conditions = {
  timeOfDay: TimeOfDay;
  visibilityKm: VisibilityKm;
  fog: number;
  cloud: number;
  rain: number;
};

export type Sensor = {
  blurPx: number;
  noiseStd: number;
  exposureJitter: number;
  exposureGain: number;
};

export type Look = {conditions: Conditions; sensor: Sensor};

export function lookOf({time, air, sensor}: LookRecord): Look {
  return {
    conditions: {
      timeOfDay: time === null ? THE_IMAGERY_S_OWN_LIGHT : momentOf(time),
      visibilityKm: air.visibility_km,
      fog: air.fog,
      cloud: air.cloud,
      rain: air.rain,
    },
    sensor: {
      blurPx: sensor.blur_px,
      noiseStd: sensor.noise_std,
      exposureJitter: sensor.exposure_jitter,
      exposureGain: sensor.exposure_gain,
    },
  };
}

export function lookWritten({conditions, sensor}: Look): LookRecord {
  return {
    time:
      conditions.timeOfDay === THE_IMAGERY_S_OWN_LIGHT
        ? null
        : momentWritten(conditions.timeOfDay),
    air: {
      visibility_km: conditions.visibilityKm,
      fog: conditions.fog,
      rain: conditions.rain,
      cloud: conditions.cloud,
    },
    sensor: {
      blur_px: sensor.blurPx,
      noise_std: sensor.noiseStd,
      exposure_jitter: sensor.exposureJitter,
      exposure_gain: sensor.exposureGain,
    },
  };
}

export function worldShown(record: WorldRecord): string {
  const {season, time} = record.settings;
  return [
    record.name,
    ...(season === null ? [] : [`season ${season}`]),
    ...(time === null ? [] : [`lit ${momentShown(momentOf(time))}`]),
  ].join(' · ');
}

export function driftShown(exposureJitter: number): string {
  return `±${Math.round(exposureJitter * PER_CENT)} %`;
}

export function hazeShown(visibilityKm: VisibilityKm): string {
  if (visibilityKm === CLEAR_AIR) {
    return 'clear air';
  }
  return `visibility ${visibilityKm < WHOLE_KILOMETRES_FROM_KM ? visibilityKm.toFixed(1) : Math.round(visibilityKm)} km`;
}

export function kilometresShown(metres: number): string {
  return `${(metres / METRES_PER_KILOMETRE).toFixed(1)} km`;
}

export function metresShown(metres: number): string {
  return `${Math.round(metres)} m`;
}

export function signedDegreesShown(degrees: number): string {
  return `${degrees > 0 ? '+' : ''}${degrees}°`;
}

export function shareShown(share: number): string {
  return `${Math.round(share * PER_CENT)} %`;
}

export function hoursAndMinutesOf(utcHour: number): {
  hours: number;
  minutes: number;
} {
  const minutes = Math.round(utcHour * MINUTES_AN_HOUR);
  return {
    hours: Math.floor(minutes / MINUTES_AN_HOUR),
    minutes: minutes % MINUTES_AN_HOUR,
  };
}

function clockOf(utcHour: number): string {
  const {hours, minutes} = hoursAndMinutesOf(utcHour);
  const twoDigits = (count: number) =>
    String(count).padStart(DIGITS_OF_A_CLOCK, '0');
  return `${twoDigits(hours)}:${twoDigits(minutes)}`;
}

export function utcHourOf(hours: number, minutes: number): number {
  return hours + minutes / MINUTES_AN_HOUR;
}

export function momentShown(moment: MomentOfADay): string {
  return `${clockOf(moment.utcHour)} UTC on ${moment.day}`;
}

export function momentWritten(moment: MomentOfADay): string {
  return `${moment.day}T${clockOf(moment.utcHour)}:00+00:00`;
}

export function momentOf(written: string): MomentOfADay {
  const moment = new Date(written);
  return {
    day: moment.toISOString().slice(0, LETTERS_OF_A_DAY),
    utcHour: utcHourOf(moment.getUTCHours(), moment.getUTCMinutes()),
  };
}

export function todayInUtc(): string {
  return new Date().toISOString().slice(0, LETTERS_OF_A_DAY);
}

export function sunShown(elevationDeg: number, azimuthDeg: number): string {
  const high = Math.round(elevationDeg);
  return high < 0
    ? `${-high}° below the horizon`
    : `${high}° up, from ${Math.round(azimuthDeg)}°`;
}
