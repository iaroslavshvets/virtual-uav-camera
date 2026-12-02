import {Select} from 'antd';
import type {ListedWorld} from '../api';
import {worldShown} from '../settings';

type Props = {
  worlds: ListedWorld[];
  chosen: string | null;
  onChoose: (name: string) => void;
};

export function WorldChoice({worlds, chosen, onChoose}: Props) {
  return (
    <Select
      aria-label="World"
      className="world-choice"
      placeholder="No world"
      disabled={chosen === null}
      value={chosen}
      onChange={onChoose}
      options={worlds.map(world => ({
        value: world.name,
        label: worldShown(world.record),
      }))}
    />
  );
}
