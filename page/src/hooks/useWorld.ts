import {useEffect, useState} from 'react';
import type {World} from '../api';
import {describedWorld, reasonOf} from '../api';

export type OpenedWorld = {world: World | null; trouble: string | null};

const NOT_OPENED_YET: OpenedWorld = {world: null, trouble: null};

export function useWorld(name: string): OpenedWorld {
  const [opened, setOpened] = useState(NOT_OPENED_YET);

  useEffect(() => {
    let wanted = true;
    setOpened(NOT_OPENED_YET);
    describedWorld(name).then(
      world => wanted && setOpened({world, trouble: null}),
      failure => wanted && setOpened({world: null, trouble: reasonOf(failure)}),
    );
    return () => {
      wanted = false;
    };
  }, [name]);

  return opened;
}
