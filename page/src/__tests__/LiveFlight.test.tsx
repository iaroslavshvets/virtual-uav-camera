import {render, screen} from '@testing-library/react';
import {describe, expect, it} from 'vitest';
import type {Pose} from '../api';
import {LiveFlight} from '../components/LiveFlight';
import {aPretendInterface} from './a-pretend-interface';
import {SMALL_LISTED} from './a-small-world';

const FRAME = 'The frame the camera draws at this pose';
const MAP = "The world's imagery with its route";
const WHERE_IT_FLIES: Pose = {
  latitude_deg: 50.78,
  longitude_deg: 30.12,
  agl_m: 640,
  yaw_deg: 90,
  roll_deg: 12,
  pitch_deg: -3,
};

describe('a live flight', () => {
  it('is shown by the frame its camera sent, where it was drawn from and the map of its world', async () => {
    const asked = aPretendInterface({
      flight: [{pose: WHERE_IT_FLIES, world: 'small'}],
    });

    render(<LiveFlight worlds={[SMALL_LISTED]} />);

    expect(await screen.findByAltText(FRAME)).toHaveAttribute(
      'src',
      expect.stringMatching(/^blob:/),
    );
    expect(screen.getByText('640 m')).toBeInTheDocument();
    expect(await screen.findByLabelText(MAP)).toBeInTheDocument();
    expect(asked.map(({address}) => address)).toContain('/api/worlds/small');
  });

  it('asks for the frame after the one it holds', async () => {
    const asked = aPretendInterface({
      flight: [
        {pose: WHERE_IT_FLIES, world: null},
        {pose: {...WHERE_IT_FLIES, agl_m: 655}, world: null},
      ],
    });

    render(<LiveFlight worlds={[]} />);

    expect(await screen.findByText('655 m')).toBeInTheDocument();
    const frames = asked
      .map(({address}) => address)
      .filter(address => address.startsWith('/api/live/frame.jpg'));
    expect(frames[0]).not.toContain('after=');
    expect(frames[1]).toContain('after=1');
    expect(frames[2]).toContain('after=2');
  });

  it('says so when no flight is sending its camera', async () => {
    aPretendInterface({flight: []});

    render(<LiveFlight worlds={[SMALL_LISTED]} />);

    expect(
      await screen.findByText('No flight is sending its camera here'),
    ).toBeInTheDocument();
    expect(screen.queryByAltText(FRAME)).not.toBeInTheDocument();
  });

  it('is shown without a map when its world is not among the worlds here', async () => {
    aPretendInterface({
      flight: [{pose: WHERE_IT_FLIES, world: 'elsewhere'}],
    });

    render(<LiveFlight worlds={[SMALL_LISTED]} />);

    expect(await screen.findByAltText(FRAME)).toBeInTheDocument();
    expect(
      screen.getByText(/world is not among the worlds here/),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText(MAP)).not.toBeInTheDocument();
  });

  it('is shown by its frames alone when its camera knows no pose and draws no world', async () => {
    aPretendInterface({flight: [{pose: null, world: null}]});

    render(<LiveFlight worlds={[SMALL_LISTED]} />);

    expect(await screen.findByAltText(FRAME)).toBeInTheDocument();
    expect(screen.queryByText('Latitude')).not.toBeInTheDocument();
    expect(
      screen.getByText(/did not say which world it draws/),
    ).toBeInTheDocument();
  });
});
