import {Flex} from 'antd';
import type {Conditions} from '../settings';
import {hazeShown, shareShown} from '../settings';
import {positionOf, VISIBILITY_SCALE, visibilityAt} from '../visibilityScale';
import type {SettingRange} from './SettingSlider';
import {SettingSlider} from './SettingSlider';
import {TimeOfDayControl} from './TimeOfDayControl';

const SHARE: SettingRange = {min: 0, max: 1, step: 0.01};

type Props = {
  conditions: Conditions;
  lightStartsOn: string;
  onChange: (conditions: Conditions) => void;
};

export function ConditionControls({
  conditions,
  lightStartsOn,
  onChange,
}: Props) {
  return (
    <Flex vertical gap="small">
      <TimeOfDayControl
        timeOfDay={conditions.timeOfDay}
        startsOn={lightStartsOn}
        onChange={timeOfDay => onChange({...conditions, timeOfDay})}
      />
      <div className="setting-sliders">
        <SettingSlider
          {...VISIBILITY_SCALE}
          label="Haze"
          shown={hazeShown(conditions.visibilityKm)}
          value={positionOf(conditions.visibilityKm)}
          onChange={position =>
            onChange({...conditions, visibilityKm: visibilityAt(position)})
          }
        />
        <SettingSlider
          {...SHARE}
          label="Fog"
          shown={shareShown(conditions.fog)}
          value={conditions.fog}
          onChange={fog => onChange({...conditions, fog})}
        />
        <SettingSlider
          {...SHARE}
          label="Cloud"
          shown={shareShown(conditions.cloud)}
          value={conditions.cloud}
          onChange={cloud => onChange({...conditions, cloud})}
        />
        <SettingSlider
          {...SHARE}
          label="Rain"
          shown={shareShown(conditions.rain)}
          value={conditions.rain}
          onChange={rain => onChange({...conditions, rain})}
        />
      </div>
    </Flex>
  );
}
