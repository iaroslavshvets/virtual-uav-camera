import {describe, expect, it} from 'vitest';
import {onTheMap, shareOfTheRouteNearest} from '../route';
import {A_SMALL_WORLD} from './a-small-world';

const MAP = {width: 600, height: 200};

describe('a place on the map', () => {
  it('is north up, its sides the bounds of the world', () => {
    const {bounds} = A_SMALL_WORLD;

    expect(onTheMap(bounds, MAP, [bounds.north, bounds.west])).toEqual({
      x: 0,
      y: 0,
    });
    expect(onTheMap(bounds, MAP, [bounds.south, bounds.east])).toEqual({
      x: MAP.width,
      y: MAP.height,
    });
  });
});

describe('the share of the route nearest a point', () => {
  const route = [
    {x: 0, y: 0},
    {x: 100, y: 0},
    {x: 100, y: 300},
  ];

  it('is the share flown to the nearest place on any leg', () => {
    expect(shareOfTheRouteNearest(route, {x: 50, y: 40})).toBeCloseTo(0.125);
    expect(shareOfTheRouteNearest(route, {x: 180, y: 100})).toBeCloseTo(0.5);
  });

  it('stays within the route beyond its ends', () => {
    expect(shareOfTheRouteNearest(route, {x: -70, y: -10})).toBe(0);
    expect(shareOfTheRouteNearest(route, {x: 90, y: 900})).toBe(1);
  });

  it('is the start of a route with no length', () => {
    expect(shareOfTheRouteNearest([{x: 5, y: 5}], {x: 9, y: 9})).toBe(0);
  });
});
