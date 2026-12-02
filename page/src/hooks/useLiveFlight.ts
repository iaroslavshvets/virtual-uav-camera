import {useEffect, useState} from 'react';
import {liveFrameOtherThan, reasonOf} from '../api';
import type {Frame} from './useFrame';
import {NOT_DRAWN_YET} from './useFrame';
import {useRevokedWhenReplaced} from './useRevokedWhenReplaced';

const WAITS_FOR_A_FRAME_S = 2;
const ASKS_AGAIN_AFTER_TROUBLE_MS = 1000;

export type LiveFlight = {
  frame: Frame;
  world: string | null;
  sending: boolean;
};

const NO_FLIGHT_SEEN_YET: LiveFlight = {
  frame: NOT_DRAWN_YET,
  world: null,
  sending: false,
};

export function useLiveFlight(): LiveFlight {
  const [flight, setFlight] = useState(NO_FLIGHT_SEEN_YET);

  useEffect(() => {
    const asking = new AbortController();
    const watch = async () => {
      let held: number | null = null;
      while (!asking.signal.aborted) {
        try {
          const frame = await liveFrameOtherThan(
            held,
            WAITS_FOR_A_FRAME_S,
            asking.signal,
          );
          if (frame === null) {
            setFlight(seen => ({...seen, sending: false}));
          } else {
            held = frame.number;
            setFlight({
              frame: {
                pictureAddress: URL.createObjectURL(frame.picture),
                pose: frame.pose,
                sun: null,
                trouble: null,
              },
              world: frame.world,
              sending: true,
            });
          }
        } catch (failure) {
          if (asking.signal.aborted) {
            return;
          }
          setFlight(seen => ({
            ...seen,
            sending: false,
            frame: {...seen.frame, trouble: reasonOf(failure)},
          }));
          await new Promise(resolve =>
            setTimeout(resolve, ASKS_AGAIN_AFTER_TROUBLE_MS),
          );
        }
      }
    };
    void watch();
    return () => asking.abort();
  }, []);

  useRevokedWhenReplaced(flight.frame.pictureAddress);

  return flight;
}
