import {useCallback, useEffect, useRef, useState} from 'react';
import {creationSoFar, reasonOf} from '../api';

const ASKED_EVERY_MS = 1000;

export type Creating = {
  running: boolean;
  said: string | null;
  trouble: string | null;
  start: (saying: string, started: () => Promise<string>) => Promise<void>;
};

type Progress = Omit<Creating, 'start'>;

const NOT_STARTED: Progress = {running: false, said: null, trouble: null};

export function useCreation(onCreated: (world: string) => void): Creating {
  const [progress, setProgress] = useState(NOT_STARTED);
  const asking = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => () => clearTimeout(asking.current), []);

  const follow = useCallback(
    async (identity: string) => {
      try {
        const creation = await creationSoFar(identity);
        if (creation.state === 'creating') {
          setProgress({
            running: true,
            said: `Creating ${creation.world}: ${creation.said}`,
            trouble: null,
          });
          asking.current = setTimeout(() => follow(identity), ASKED_EVERY_MS);
        } else if (creation.state === 'failed') {
          setProgress({
            running: false,
            said: null,
            trouble: `${creation.world} was not created: ${creation.error}`,
          });
        } else {
          setProgress(NOT_STARTED);
          onCreated(creation.world);
        }
      } catch (failure) {
        setProgress({running: false, said: null, trouble: reasonOf(failure)});
      }
    },
    [onCreated],
  );

  const start = useCallback(
    async (saying: string, started: () => Promise<string>) => {
      setProgress({running: true, said: saying, trouble: null});
      try {
        await follow(await started());
      } catch (failure) {
        setProgress({running: false, said: null, trouble: reasonOf(failure)});
      }
    },
    [follow],
  );

  return {...progress, start};
}
