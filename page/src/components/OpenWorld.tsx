import {Alert, Spin} from 'antd';
import type {ReactNode} from 'react';
import type {World} from '../api';
import {useWorld} from '../hooks/useWorld';

type Props = {name: string; children: (world: World) => ReactNode};

export function OpenWorld({name, children}: Props) {
  const {world, trouble} = useWorld(name);
  if (trouble !== null) {
    return <Alert type="error" showIcon title={trouble} />;
  }
  if (world === null) {
    return <Spin />;
  }
  return children(world);
}
