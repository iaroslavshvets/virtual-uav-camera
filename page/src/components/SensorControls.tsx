import {Flex, Typography} from 'antd';
import type {Sensor} from '../settings';
import {driftShown} from '../settings';
import type {SettingRange} from './SettingSlider';
import {SettingSlider} from './SettingSlider';

const BLUR_PX: SettingRange = {min: 0, max: 5, step: 0.1};
const NOISE_LEVELS: SettingRange = {min: 0, max: 20, step: 0.5};
const EXPOSURE_JITTER: SettingRange = {min: 0, max: 0.3, step: 0.01};
const EXPOSURE_GAIN: SettingRange = {min: 0.3, max: 2, step: 0.05};

type Props = {sensor: Sensor; onChange: (sensor: Sensor) => void};

export function SensorControls({sensor, onChange}: Props) {
  return (
    <Flex vertical gap="small">
      <div className="setting-sliders">
        <SettingSlider
          {...BLUR_PX}
          label="Sensor blur"
          shown={`${sensor.blurPx.toFixed(1)} px`}
          value={sensor.blurPx}
          onChange={blurPx => onChange({...sensor, blurPx})}
        />
        <SettingSlider
          {...NOISE_LEVELS}
          label="Sensor noise"
          shown={`${sensor.noiseStd.toFixed(1)} levels`}
          value={sensor.noiseStd}
          onChange={noiseStd => onChange({...sensor, noiseStd})}
        />
        <SettingSlider
          {...EXPOSURE_GAIN}
          label="Exposure"
          shown={`×${sensor.exposureGain.toFixed(2)}`}
          value={sensor.exposureGain}
          onChange={exposureGain => onChange({...sensor, exposureGain})}
        />
        <SettingSlider
          {...EXPOSURE_JITTER}
          label="Exposure drift"
          shown={driftShown(sensor.exposureJitter)}
          value={sensor.exposureJitter}
          onChange={exposureJitter => onChange({...sensor, exposureJitter})}
        />
      </div>
      <Typography.Text type="secondary">
        The exposure drifts from frame to frame in a flight, which a still
        frame does not show.
      </Typography.Text>
    </Flex>
  );
}
