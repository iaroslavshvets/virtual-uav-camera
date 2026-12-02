import {useCallback, useEffect, useState} from 'react';
import type {ListedWorld} from '../api';
import {listedWorlds, reasonOf} from '../api';

export type Worlds = {
  worlds: ListedWorld[] | null;
  trouble: string | null;
  relist: () => Promise<void>;
};

export function useWorlds(): Worlds {
  const [worlds, setWorlds] = useState<ListedWorld[] | null>(null);
  const [trouble, setTrouble] = useState<string | null>(null);

  const relist = useCallback(async () => {
    try {
      setWorlds(await listedWorlds());
      setTrouble(null);
    } catch (failure) {
      setTrouble(`The worlds could not be listed: ${reasonOf(failure)}`);
    }
  }, []);

  useEffect(() => {
    void relist();
  }, [relist]);

  return {worlds, trouble, relist};
}
