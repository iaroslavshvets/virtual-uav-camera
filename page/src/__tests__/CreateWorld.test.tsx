import {fireEvent, render, screen, waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {ConfigProvider} from 'antd';
import {describe, expect, it, vi} from 'vitest';
import type {Creation} from '../api';
import {CreateWorld} from '../components/CreateWorld';
import type {Asked} from './a-pretend-interface';
import {aPretendInterface, creationsStarted} from './a-pretend-interface';
import {DEFAULT_SETTINGS} from './a-small-world';

const WAYPOINTS = 'QGC WPL 110';
const CREATED_WITHIN_MS = 4000;
const ARROW_RIGHT = {key: 'ArrowRight', keyCode: 39};
const CREATING: Creation = {
  world: '9f3e2a7c1b0d4e85',
  state: 'creating',
  said: 'fetching 12 imagery tiles',
  error: null,
};
const CREATED: Creation = {...CREATING, state: 'created', said: 'done'};
// Without it the modal's animations never end here, so it neither shows nor goes.
const NO_ANIMATION = {token: {motion: false}};

async function theFormOpened(creations: Creation[] = [CREATING, CREATED]) {
  const asked = aPretendInterface({creations});
  const onCreated = vi.fn();
  render(
    <ConfigProvider theme={NO_ANIMATION}>
      <CreateWorld onCreated={onCreated} />
    </ConfigProvider>,
  );
  await userEvent.click(screen.getByRole('button', {name: 'Create a world'}));
  await screen.findByLabelText('Field of view');
  return {asked, onCreated};
}

async function theRoutePicked(): Promise<void> {
  const [route] = document.querySelectorAll<HTMLInputElement>(
    'input[type="file"]',
  );
  await userEvent.upload(
    route as HTMLInputElement,
    new File([WAYPOINTS], 'route.waypoints'),
  );
}

async function written(label: string, value: string): Promise<void> {
  const field = screen.getByLabelText(label);
  await userEvent.clear(field);
  await userEvent.type(field, value);
}

async function created(asked: Asked[]): Promise<unknown> {
  await userEvent.click(screen.getByRole('button', {name: 'Create'}));
  await waitFor(() => expect(creationsStarted(asked)).toHaveLength(1));
  return creationsStarted(asked)[0]?.body;
}

describe('creating a world', () => {
  it('starts from every setting at its default', async () => {
    const opened = await theFormOpened();
    await theRoutePicked();

    expect(await created(opened.asked)).toEqual({
      route: WAYPOINTS,
      settings: DEFAULT_SETTINGS,
    });
  });

  it('sends the route and the settings that were changed, says how it goes, and hands over the world', async () => {
    const opened = await theFormOpened();
    await theRoutePicked();
    await written('Field of view', '80');
    await written('Off the route', '250');
    fireEvent.keyDown(screen.getByRole('slider', {name: 'Fog'}), ARROW_RIGHT);

    const body = await created(opened.asked);

    expect(body).toEqual({
      route: WAYPOINTS,
      settings: {
        ...DEFAULT_SETTINGS,
        camera: {...DEFAULT_SETTINGS.camera, field_of_view_deg: 80},
        flight: {...DEFAULT_SETTINGS.flight, off_route_m: 250},
        air: {...DEFAULT_SETTINGS.air, fog: 0.01},
      },
    });
    expect(
      await screen.findByText(
        'Creating 9f3e2a7c1b0d4e85: fetching 12 imagery tiles',
      ),
    ).toBeInTheDocument();
    await waitFor(
      () => expect(opened.onCreated).toHaveBeenCalledWith('9f3e2a7c1b0d4e85'),
      {timeout: CREATED_WITHIN_MS},
    );
  });

  it('asks for the ground held around the view only when it is given', async () => {
    const opened = await theFormOpened();
    await theRoutePicked();
    await written('Ground around the view', '175');

    const body = (await created(opened.asked)) as {settings: typeof DEFAULT_SETTINGS};

    expect(body.settings.flight).toEqual({
      ...DEFAULT_SETTINGS.flight,
      ground_around_the_view_m: 175,
    });
  });

  it('asks for the season and the imagery release that are picked', async () => {
    const opened = await theFormOpened();
    await theRoutePicked();
    await written('Season', '2026-07-10{Enter}');
    await userEvent.click(screen.getByLabelText('Imagery release'));
    await userEvent.click(await screen.findByText('A release by its number'));
    await written('Release number', '7110');

    const body = (await created(opened.asked)) as {settings: typeof DEFAULT_SETTINGS};

    expect(body.settings.season).toBe('2026-07-10');
    expect(body.settings.imagery).toEqual({
      source: 'esri_wayback',
      release: 7110,
    });
  });

  it('asks for the imagery of a tile server, with its credit and its largest zoom', async () => {
    const opened = await theFormOpened();
    await theRoutePicked();
    await userEvent.click(screen.getByLabelText('Imagery source'));
    await userEvent.click(await screen.findByText('A tile server'));
    await written('Address', 'https://tiles.example/{{z}/{{x}/{{y}.png');
    await written('Credit', 'Our own survey');
    await written('Largest zoom', '18');

    const body = (await created(opened.asked)) as {
      settings: typeof DEFAULT_SETTINGS;
    };

    expect(body.settings.imagery).toEqual({
      source: 'tile_server',
      address: 'https://tiles.example/{z}/{x}/{y}.png',
      credit: 'Our own survey',
      largest_zoom: 18,
    });
  });

  it('says why a world was not created', async () => {
    const opened = await theFormOpened([
      {
        ...CREATING,
        state: 'failed',
        error: 'the waypoints file is not QGC WPL 110',
      },
    ]);
    await theRoutePicked();

    await created(opened.asked);

    expect(
      await screen.findByText(
        '9f3e2a7c1b0d4e85 was not created: the waypoints file is not QGC WPL 110',
      ),
    ).toBeInTheDocument();
    expect(opened.onCreated).not.toHaveBeenCalled();
  });

  it('creates nothing until a route is picked', async () => {
    const opened = await theFormOpened();

    await userEvent.click(screen.getByRole('button', {name: 'Create'}));

    expect(await screen.findByText('Pick the route')).toBeInTheDocument();
    expect(creationsStarted(opened.asked)).toEqual([]);
  });

  it('stays open on a click beside it and on Escape', async () => {
    await theFormOpened();

    await userEvent.click(
      document.querySelector('.ant-modal-wrap') as HTMLElement,
    );
    await userEvent.keyboard('{Escape}');

    expect(screen.getByLabelText('Field of view')).toBeVisible();
  });

  it.each([
    ['its Close button', (close: HTMLElement) => close.textContent === 'Close'],
    ['its cross', (close: HTMLElement) => close.textContent !== 'Close'],
  ])('closes on %s', async (_, isTheOne) => {
    await theFormOpened();
    const close = screen
      .getAllByRole('button', {name: 'Close'})
      .find(isTheOne) as HTMLElement;

    await userEvent.click(close);

    await waitFor(() =>
      expect(screen.queryByLabelText('Field of view')).not.toBeInTheDocument(),
    );
  });
});
