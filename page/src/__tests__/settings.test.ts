import {describe, expect, it} from 'vitest';
import {frameAddress} from '../api';
import {
  CLEAR_AIR,
  FLIGHT_AT_ITS_PLANNED_START,
  hazeShown,
  lookOf,
  lookWritten,
  momentShown,
  momentWritten,
  signedDegreesShown,
  sunShown,
  THE_IMAGERY_S_OWN_LIGHT,
  utcHourOf,
} from '../settings';
import {positionOf, VISIBILITY_SCALE, visibilityAt} from '../visibilityScale';
import {askedIn, lookAskedIn} from './a-pretend-interface';
import {DEFAULT_SETTINGS, THE_SMALL_WORLD_IN_SUMMER} from './a-small-world';

describe('the visibility scale', () => {
  it('runs from half a kilometre to clear air, each step the same ratio', () => {
    expect(visibilityAt(VISIBILITY_SCALE.min)).toBeCloseTo(0.5);
    expect(visibilityAt(50)).toBeCloseTo(10);
    expect(visibilityAt(VISIBILITY_SCALE.max - 1)).toBeLessThan(200);
    expect(visibilityAt(VISIBILITY_SCALE.max)).toBe(CLEAR_AIR);
  });

  it('puts every visibility back at the position it was set from', () => {
    for (
      let position = VISIBILITY_SCALE.min;
      position <= VISIBILITY_SCALE.max;
      position += VISIBILITY_SCALE.step
    ) {
      expect(positionOf(visibilityAt(position))).toBe(position);
    }
  });
});

describe('haze', () => {
  it('is shown as the visibility it leaves, until the air is clear', () => {
    expect(hazeShown(0.5)).toBe('visibility 0.5 km');
    expect(hazeShown(visibilityAt(50))).toBe('visibility 10 km');
    expect(hazeShown(CLEAR_AIR)).toBe('clear air');
  });
});

describe('an angle off the planned attitude', () => {
  it('is shown with the side it is to', () => {
    expect([-20, 0, 15].map(signedDegreesShown)).toEqual([
      '-20°',
      '0°',
      '+15°',
    ]);
  });
});

describe('a look', () => {
  it('is read from the settings and written back as it was', () => {
    const settings = THE_SMALL_WORLD_IN_SUMMER.record.settings;
    const written = {...settings, time: '2026-07-10T14:30:00+00:00'};

    expect(lookWritten(lookOf(written))).toEqual({
      time: written.time,
      air: written.air,
      sensor: written.sensor,
    });
  });

  it('reads its time as a moment of a day in UTC', () => {
    const look = lookOf({
      ...DEFAULT_SETTINGS,
      time: '2026-07-10T16:30:00+02:00',
    });

    expect(look.conditions.timeOfDay).toEqual({
      day: '2026-07-10',
      utcHour: 14.5,
    });
  });

  it("is lit by the imagery's own light when it has no time", () => {
    expect(lookOf(DEFAULT_SETTINGS).conditions.timeOfDay).toBe(
      THE_IMAGERY_S_OWN_LIGHT,
    );
  });
});

describe('the frame asked for', () => {
  it('leaves the height to the planned flight and asks for the look it is drawn under', () => {
    const look = lookWritten(lookOf(DEFAULT_SETTINGS));

    const address = frameAddress('small', FLIGHT_AT_ITS_PLANNED_START, look);

    expect(address.startsWith('/api/worlds/small/frame.jpg?')).toBe(true);
    expect(askedIn(address).has('agl_m')).toBe(false);
    expect(lookAskedIn(askedIn(address))).toEqual(look);
  });

  it('names the height and the attitude that were set', () => {
    const address = frameAddress(
      'small',
      {...FLIGHT_AT_ITS_PLANNED_START, along: 0.25, heightM: 250, rollDeg: -10},
      lookWritten(lookOf(DEFAULT_SETTINGS)),
    );

    expect(Object.fromEntries(askedIn(address))).toMatchObject({
      along: '0.25',
      agl_m: '250',
      roll_deg: '-10',
    });
  });
});

describe('a time of day', () => {
  it('is shown as a clock in UTC on its day', () => {
    expect(momentShown({day: '2026-07-10', utcHour: 0})).toBe(
      '00:00 UTC on 2026-07-10',
    );
    expect(momentShown({day: '2026-07-10', utcHour: utcHourOf(9, 15)})).toBe(
      '09:15 UTC on 2026-07-10',
    );
    expect(momentShown({day: '2026-07-10', utcHour: utcHourOf(23, 59)})).toBe(
      '23:59 UTC on 2026-07-10',
    );
  });

  it('is written as the moment the server lights a frame by', () => {
    expect(momentWritten({day: '2026-07-10', utcHour: 9.25})).toBe(
      '2026-07-10T09:15:00+00:00',
    );
  });

  it('names a sun above the horizon by its height and bearing, and one below by its depth', () => {
    expect(sunShown(58.66, 158.29)).toBe('59° up, from 158°');
    expect(sunShown(-6.4, 320)).toBe('6° below the horizon');
  });
});
