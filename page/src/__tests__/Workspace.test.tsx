import {fireEvent, render, screen, waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {describe, expect, it, vi} from 'vitest';
import type {Creation, LookRecord, World} from '../api';
import {Workspace} from '../components/Workspace';
import type {Asked} from './a-pretend-interface';
import {
  aPretendInterface,
  creationsStarted,
  framesAsked,
  lookAskedIn,
} from './a-pretend-interface';
import {
  A_SMALL_WORLD,
  THE_SMALL_WORLD_AT_DUSK,
  THE_SMALL_WORLD_IN_SUMMER,
  THE_SMALL_WORLD_OVER_OUR_OWN_TILES,
  THE_SMALL_WORLD_SHARPER_WHERE_A_FRAME_IS_FINER,
  THE_SMALL_WORLD_WITH_A_SOFT_SENSOR,
} from './a-small-world';

const ARROW_RIGHT = {key: 'ArrowRight', keyCode: 39};
const ARROW_LEFT = {key: 'ArrowLeft', keyCode: 37};
const MAP_SHOWN = {width: 600, height: 200};
const HALFWAY = 0.5;
const CREATED_WITHIN_MS = 4000;
const NEW_WORLD = 'New world with this look';
const THE_SMALL_WORLD_S_LOOK: LookRecord = {
  time: null,
  air: A_SMALL_WORLD.record.settings.air,
  sensor: A_SMALL_WORLD.record.settings.sensor,
};

async function aWorkspaceWithItsFirstFrame(
  world: World = A_SMALL_WORLD,
  creations: Creation[] = [],
  onWorldMade: (world: string) => void = vi.fn(),
): Promise<Asked[]> {
  const asked = aPretendInterface({creations});
  render(<Workspace world={world} onWorldMade={onWorldMade} />);
  await screen.findByAltText('The frame the camera draws at this pose');
  return asked;
}

function movedOneStep(setting: string, arrow = ARROW_RIGHT): void {
  fireEvent.keyDown(screen.getByRole('slider', {name: setting}), arrow);
}

async function picked(picker: string, written: string): Promise<void> {
  const user = userEvent.setup();
  const input = screen.getByLabelText(picker);
  await user.click(input);
  await user.clear(input);
  await user.type(input, `${written}{Enter}`);
}

async function untilTheLastFrameAsks(asked: Asked[], holds: [string, unknown]) {
  const [name, value] = holds;
  await waitFor(() => expect(framesAsked(asked).at(-1)?.get(name)).toBe(value));
}

function lastLook(asked: Asked[]): LookRecord {
  return lookAskedIn(framesAsked(asked).at(-1));
}

async function untilTheLastLookIs(asked: Asked[], look: LookRecord) {
  await waitFor(() => expect(lastLook(asked)).toEqual(look));
}

describe('the workspace of a world', () => {
  it("draws the first frame as the flight is planned, under the world's own look", async () => {
    const asked = await aWorkspaceWithItsFirstFrame();

    const [first] = framesAsked(asked);
    expect(first?.get('along')).toBe('0');
    expect(first?.has('agl_m')).toBe(false);
    expect(lookAskedIn(first)).toEqual(THE_SMALL_WORLD_S_LOOK);
    expect(screen.getByText('planned, 400 m')).toBeInTheDocument();
    expect(screen.getByText('clear air')).toBeInTheDocument();
  });

  it('draws another frame when a flight setting is moved', async () => {
    const asked = await aWorkspaceWithItsFirstFrame();

    movedOneStep('Roll');

    await untilTheLastFrameAsks(asked, ['roll_deg', '1']);
    expect(screen.getByText('+1°')).toBeInTheDocument();
  });

  it('goes back to the height the flight is planned at', async () => {
    const asked = await aWorkspaceWithItsFirstFrame();

    movedOneStep('Height above ground');
    await untilTheLastFrameAsks(asked, ['agl_m', '405']);
    fireEvent.click(screen.getByRole('button', {name: 'As planned'}));

    await untilTheLastFrameAsks(asked, ['agl_m', null]);
    expect(await screen.findByText('planned, 400 m')).toBeInTheDocument();
  });

  it('tries the fog that is moved on the frame', async () => {
    const asked = await aWorkspaceWithItsFirstFrame();

    movedOneStep('Fog');

    await untilTheLastLookIs(asked, {
      ...THE_SMALL_WORLD_S_LOOK,
      air: {...THE_SMALL_WORLD_S_LOOK.air, fog: 0.01},
    });
  });

  it("puts the world's own look back", async () => {
    const asked = await aWorkspaceWithItsFirstFrame();

    movedOneStep('Fog');
    movedOneStep('Sensor blur');
    await waitFor(() => expect(lastLook(asked).sensor.blur_px).toBe(0.1));
    fireEvent.click(screen.getByRole('button', {name: "World's own look"}));

    await untilTheLastLookIs(asked, THE_SMALL_WORLD_S_LOOK);
  });

  it('draws haze of the visibility one step below clear air', async () => {
    const asked = await aWorkspaceWithItsFirstFrame();

    movedOneStep('Haze', ARROW_LEFT);

    await waitFor(() =>
      expect(lastLook(asked).air.visibility_km).toBeCloseTo(188.4, 1),
    );
    expect(screen.getByText('visibility 188 km')).toBeInTheDocument();
  });

  it("draws a world that has no time in the imagery's own light", async () => {
    await aWorkspaceWithItsFirstFrame();

    expect(screen.getByText("the imagery's own light")).toBeInTheDocument();
    expect(screen.queryByText('Sun')).not.toBeInTheDocument();
  });

  it('draws a world created at a time of day lit at that time', async () => {
    const asked = await aWorkspaceWithItsFirstFrame(THE_SMALL_WORLD_AT_DUSK);

    expect(lastLook(asked).time).toBe('2026-07-10T19:15:00+00:00');
    expect(screen.getByText('19:15 UTC on 2026-07-10')).toBeInTheDocument();
    expect(await screen.findByText('34° up, from 213°')).toBeInTheDocument();
  });

  it('lights the frame as the sun stands at the time that is picked', async () => {
    const asked = await aWorkspaceWithItsFirstFrame(THE_SMALL_WORLD_IN_SUMMER);

    await picked('Time of day, UTC', '14:30');

    await waitFor(() =>
      expect(lastLook(asked).time).toBe('2026-07-18T14:30:00+00:00'),
    );
    expect(screen.getByText('14:30 UTC on 2026-07-18')).toBeInTheDocument();
    expect(screen.getByLabelText('Time of day, UTC')).toHaveValue('14:30');
    expect(screen.getByLabelText('Day')).toHaveValue('2026-07-18');
    expect(await screen.findByText('34° up, from 213°')).toBeInTheDocument();
  });

  it('lights the frame on the day that is picked, at midday until a time is', async () => {
    const asked = await aWorkspaceWithItsFirstFrame(THE_SMALL_WORLD_IN_SUMMER);

    await picked('Day', '2026-01-15');
    await waitFor(() =>
      expect(lastLook(asked).time).toBe('2026-01-15T12:00:00+00:00'),
    );
    await picked('Time of day, UTC', '07:45');

    await waitFor(() =>
      expect(lastLook(asked).time).toBe('2026-01-15T07:45:00+00:00'),
    );
  });

  it("starts a world that has no season on today's date", async () => {
    const asked = await aWorkspaceWithItsFirstFrame();

    await picked('Time of day, UTC', '14:30');

    const today = new Date().toISOString().slice(0, 'yyyy-mm-dd'.length);
    await waitFor(() =>
      expect(lastLook(asked).time).toBe(`${today}T14:30:00+00:00`),
    );
  });

  it("goes back to the imagery's own light", async () => {
    const asked = await aWorkspaceWithItsFirstFrame(THE_SMALL_WORLD_IN_SUMMER);

    await picked('Time of day, UTC', '14:30');
    await waitFor(() => expect(lastLook(asked).time).not.toBeNull());
    fireEvent.click(screen.getByRole('button', {name: "Imagery's own light"}));

    await waitFor(() => expect(lastLook(asked).time).toBeNull());
    await waitFor(() =>
      expect(screen.queryByText('Sun')).not.toBeInTheDocument(),
    );
  });

  it('draws the first frame through the sensor the world was created with', async () => {
    const asked = await aWorkspaceWithItsFirstFrame(
      THE_SMALL_WORLD_WITH_A_SOFT_SENSOR,
    );

    expect(lookAskedIn(framesAsked(asked)[0]).sensor).toEqual(
      THE_SMALL_WORLD_WITH_A_SOFT_SENSOR.record.settings.sensor,
    );
    expect(screen.getByText('1.5 px')).toBeInTheDocument();
    expect(screen.getByText('6.0 levels')).toBeInTheDocument();
    expect(screen.getByText('±12 %')).toBeInTheDocument();
  });

  it('tries the sensor noise and exposure that are moved on the frame', async () => {
    const asked = await aWorkspaceWithItsFirstFrame();

    movedOneStep('Sensor noise');
    movedOneStep('Exposure');

    await waitFor(() =>
      expect(lastLook(asked).sensor).toEqual({
        ...THE_SMALL_WORLD_S_LOOK.sensor,
        noise_std: 2.5,
        exposure_gain: 1.05,
      }),
    );
    expect(screen.getByText('×1.05')).toBeInTheDocument();
  });

  it('creates a world like this one under the look that is tried, and hands it over', async () => {
    const onWorldMade = vi.fn();
    const asked = await aWorkspaceWithItsFirstFrame(
      A_SMALL_WORLD,
      [
        {world: 'alike', state: 'creating', said: 'sharing the ground', error: null},
        {world: 'alike', state: 'created', said: 'done', error: null},
      ],
      onWorldMade,
    );
    expect(screen.getByRole('button', {name: NEW_WORLD})).toBeDisabled();

    movedOneStep('Fog');
    fireEvent.click(screen.getByRole('button', {name: NEW_WORLD}));

    await waitFor(() =>
      expect(creationsStarted(asked)).toEqual([
        {
          address: '/api/worlds/small/creations',
          method: 'POST',
          body: {
            look: {
              ...THE_SMALL_WORLD_S_LOOK,
              air: {...THE_SMALL_WORLD_S_LOOK.air, fog: 0.01},
            },
          },
        },
      ]),
    );
    expect(
      await screen.findByText('Creating alike: sharing the ground'),
    ).toBeInTheDocument();
    await waitFor(() => expect(onWorldMade).toHaveBeenCalledWith('alike'), {
      timeout: CREATED_WITHIN_MS,
    });
  });

  it('says which day a seasoned world shows', async () => {
    await aWorkspaceWithItsFirstFrame(THE_SMALL_WORLD_IN_SUMMER);

    expect(screen.getByText('Season shown')).toBeInTheDocument();
    expect(
      screen.getByText('2026-07-18, by Sentinel-2 (asked for 2026-07-10)'),
    ).toBeInTheDocument();
  });

  it('says nothing of a season for a world that has none', async () => {
    await aWorkspaceWithItsFirstFrame();

    expect(screen.queryByText('Season shown')).not.toBeInTheDocument();
  });

  it('says what camera the world was created for and how far its flight may stray', async () => {
    await aWorkspaceWithItsFirstFrame();

    expect(
      screen.getByText('80° field of view, tilted 90° down, 640 by 480 pixels'),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        'up to 250 m off the route and 50 m above its plan, rolled up to 30°',
      ),
    ).toBeInTheDocument();
  });

  it("says a world's imagery is Esri's, whom it is credited to, and its release", async () => {
    await aWorkspaceWithItsFirstFrame();

    expect(
      screen.getByText(
        'Esri World Imagery Wayback, credited to Esri, Vantor, Earthstar Geographics, and the GIS User Community',
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('2022-11-02 (number 7110)')).toBeInTheDocument();
  });

  it("says where a tile server's imagery came from and whom it is credited to", async () => {
    await aWorkspaceWithItsFirstFrame(THE_SMALL_WORLD_OVER_OUR_OWN_TILES);

    expect(
      screen.getByText(
        'https://tiles.example/{z}/{x}/{y}.png, credited to Our own survey',
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText('Imagery release')).not.toBeInTheDocument();
    expect(screen.queryByText('Pictures taken')).not.toBeInTheDocument();
  });

  it('says how sharp a world is and from below what height', async () => {
    await aWorkspaceWithItsFirstFrame(
      THE_SMALL_WORLD_SHARPER_WHERE_A_FRAME_IS_FINER,
    );

    expect(screen.getByText('Sharper imagery')).toBeInTheDocument();
    expect(
      screen.getByText(
        'zoom 17 below 432 m (12 tiles), zoom 18 below 216 m (9 tiles)',
      ),
    ).toBeInTheDocument();
  });

  it('says nothing of sharper imagery for a world that holds none', async () => {
    await aWorkspaceWithItsFirstFrame();

    expect(screen.queryByText('Sharper imagery')).not.toBeInTheDocument();
  });

  it('moves the aircraft to the place on the route nearest a click on the map', async () => {
    const asked = await aWorkspaceWithItsFirstFrame();
    const map = screen.getByLabelText("The world's imagery with its route");
    map.getBoundingClientRect = () =>
      new DOMRect(0, 0, MAP_SHOWN.width, MAP_SHOWN.height);

    fireEvent.click(map, {
      clientX: MAP_SHOWN.width * HALFWAY,
      clientY: MAP_SHOWN.height / 10,
    });

    await waitFor(() =>
      expect(Number(framesAsked(asked).at(-1)?.get('along'))).toBeCloseTo(
        HALFWAY,
      ),
    );
  });
});
