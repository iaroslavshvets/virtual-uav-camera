import {useEffect, useState} from 'react';
import type {Pose, Sun} from '../api';
import {drawnFrame, reasonOf} from '../api';
import {useRevokedWhenReplaced} from './useRevokedWhenReplaced';

const REDRAW_AFTER_MS = 90;

export type Frame = {
  pictureAddress: string | null;
  pose: Pose | null;
  sun: Sun | null;
  trouble: string | null;
};

export const NOT_DRAWN_YET: Frame = {
  pictureAddress: null,
  pose: null,
  sun: null,
  trouble: null,
};

export function useFrame(address: string): Frame {
  const [frame, setFrame] = useState(NOT_DRAWN_YET);

  useEffect(() => {
    const asking = new AbortController();
    const soon = setTimeout(async () => {
      try {
        const drawn = await drawnFrame(address, asking.signal);
        setFrame({
          pictureAddress: URL.createObjectURL(drawn.picture),
          pose: drawn.pose,
          sun: drawn.sun,
          trouble: null,
        });
      } catch (failure) {
        if (!asking.signal.aborted) {
          setFrame(shown => ({...shown, trouble: reasonOf(failure)}));
        }
      }
    }, REDRAW_AFTER_MS);
    return () => {
      clearTimeout(soon);
      asking.abort();
    };
  }, [address]);

  useRevokedWhenReplaced(frame.pictureAddress);

  return frame;
}
