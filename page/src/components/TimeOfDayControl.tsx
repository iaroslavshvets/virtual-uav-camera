import {Button, DatePicker, Flex, TimePicker, Typography} from 'antd';
import dayjs from 'dayjs';
import type {TimeOfDay} from '../settings';
import {
  hoursAndMinutesOf,
  MIDDAY_UTC_HOUR,
  momentShown,
  THE_IMAGERY_S_OWN_LIGHT,
  utcHourOf,
} from '../settings';

const CLOCK = 'HH:mm';
const A_DAY_WITH_EVERY_HOUR = {year: 2000, month: 0, day: 1};

function onTheClock(utcHour: number) {
  const {hours, minutes} = hoursAndMinutesOf(utcHour);
  const {year, month, day} = A_DAY_WITH_EVERY_HOUR;
  return dayjs(new Date(year, month, day, hours, minutes));
}

type Props = {
  timeOfDay: TimeOfDay;
  startsOn: string;
  onChange: (timeOfDay: TimeOfDay) => void;
};

export function TimeOfDayControl({timeOfDay, startsOn, onChange}: Props) {
  const lit = timeOfDay !== THE_IMAGERY_S_OWN_LIGHT;
  const day = timeOfDay?.day ?? startsOn;
  return (
    <div>
      <Flex justify="space-between" align="baseline" gap="small">
        <Typography.Text>Time of day</Typography.Text>
        <Typography.Text type="secondary">
          {lit ? momentShown(timeOfDay) : "the imagery's own light"}
        </Typography.Text>
      </Flex>
      <Flex align="center" gap="small" wrap className="time-of-day">
        <DatePicker
          aria-label="Day"
          size="small"
          allowClear={false}
          value={dayjs(day)}
          onChange={(_, written) =>
            typeof written === 'string' &&
            written !== '' &&
            onChange({
              day: written,
              utcHour: timeOfDay?.utcHour ?? MIDDAY_UTC_HOUR,
            })
          }
        />
        <TimePicker
          aria-label="Time of day, UTC"
          size="small"
          format={CLOCK}
          allowClear={false}
          needConfirm={false}
          showNow={false}
          placeholder="UTC"
          value={lit ? onTheClock(timeOfDay.utcHour) : null}
          onChange={picked =>
            picked !== null &&
            onChange({day, utcHour: utcHourOf(picked.hour(), picked.minute())})
          }
        />
        <Button
          size="small"
          disabled={!lit}
          onClick={() => onChange(THE_IMAGERY_S_OWN_LIGHT)}
        >
          Imagery's own light
        </Button>
      </Flex>
    </div>
  );
}
