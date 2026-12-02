import type {VisibilityKm} from './settings';
import {CLEAR_AIR} from './settings';

const LOWEST_VISIBILITY_KM = 0.5;
const CLEAR_AIR_FROM_KM = 200;
const CLEAR_OVER_LOWEST = CLEAR_AIR_FROM_KM / LOWEST_VISIBILITY_KM;

export const VISIBILITY_SCALE = {min: 0, max: 100, step: 1};

export function visibilityAt(position: number): VisibilityKm {
  if (position >= VISIBILITY_SCALE.max) {
    return CLEAR_AIR;
  }
  return (
    LOWEST_VISIBILITY_KM *
    CLEAR_OVER_LOWEST ** (position / VISIBILITY_SCALE.max)
  );
}

export function positionOf(visibilityKm: VisibilityKm): number {
  if (visibilityKm === CLEAR_AIR) {
    return VISIBILITY_SCALE.max;
  }
  return Math.round(
    (VISIBILITY_SCALE.max * Math.log(visibilityKm / LOWEST_VISIBILITY_KM)) /
      Math.log(CLEAR_OVER_LOWEST),
  );
}
