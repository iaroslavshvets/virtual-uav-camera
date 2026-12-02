import {Segmented} from 'antd';

export type View = 'planned' | 'live';

const VIEWS: {value: View; label: string}[] = [
  {value: 'planned', label: 'Planned route'},
  {value: 'live', label: 'Live flight'},
];

type Props = {view: View; onChoose: (view: View) => void};

export function ViewChoice({view, onChoose}: Props) {
  return <Segmented options={VIEWS} value={view} onChange={onChoose} />;
}
