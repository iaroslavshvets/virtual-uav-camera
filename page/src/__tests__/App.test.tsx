import {fireEvent, render, screen} from '@testing-library/react';
import {describe, expect, it} from 'vitest';
import {App} from '../App';
import {aPretendInterface} from './a-pretend-interface';
import {ANOTHER_LISTED, SMALL_LISTED} from './a-small-world';

describe('the page', () => {
  it('opens the first world and shows what it holds', async () => {
    const asked = aPretendInterface({worlds: [SMALL_LISTED, ANOTHER_LISTED]});

    render(<App />);

    expect(await screen.findByText('2017-05-05')).toBeInTheDocument();
    expect(
      await screen.findByAltText('The frame the camera draws at this pose'),
    ).toHaveAttribute('src', expect.stringMatching(/^blob:/));
    expect(asked.map(({address}) => address)).toContain('/api/worlds/small');
    expect(asked.map(({address}) => address)).not.toContain(
      '/api/worlds/another',
    );
  });

  it('shows a live flight in place of the planned route when asked to', async () => {
    const asked = aPretendInterface({
      worlds: [SMALL_LISTED],
      flight: [{pose: null, world: 'small'}],
    });
    render(<App />);
    await screen.findByText('2017-05-05');

    fireEvent.click(screen.getByText('Live flight'));

    expect(
      await screen.findByLabelText(
        "The world's imagery with its route",
      ),
    ).toBeInTheDocument();
    expect(
      asked.some(({address}) => address.startsWith('/api/live/frame.jpg')),
    ).toBe(true);
    expect(screen.queryByRole('slider')).not.toBeInTheDocument();
  });

  it('says there is no world when none is listed', async () => {
    aPretendInterface({worlds: []});

    render(<App />);

    expect(
      await screen.findByText(/There is no world here yet/),
    ).toBeInTheDocument();
  });

  it('says why the worlds could not be listed', async () => {
    aPretendInterface({
      refusal: {status: 500, error: 'the folder cannot be read'},
    });

    render(<App />);

    expect(
      await screen.findByText(
        'The worlds could not be listed: the folder cannot be read',
      ),
    ).toBeInTheDocument();
  });
});
