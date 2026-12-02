import {Flex, Slider, Typography} from 'antd';
import type {ReactNode} from 'react';

export type SettingRange = {min: number; max: number; step: number};

type Props = SettingRange & {
  label: string;
  shown: string;
  value: number;
  onChange: (value: number) => void;
  beside?: ReactNode;
};

export function SettingSlider({label, shown, beside, ...slider}: Props) {
  return (
    <div>
      <Flex justify="space-between" align="baseline" gap="small">
        <Typography.Text>{label}</Typography.Text>
        <Typography.Text type="secondary">{shown}</Typography.Text>
      </Flex>
      <Flex align="center" gap="small">
        <Slider
          {...slider}
          className="setting-slider"
          ariaLabelForHandle={label}
          tooltip={{open: false}}
        />
        {beside}
      </Flex>
    </div>
  );
}
