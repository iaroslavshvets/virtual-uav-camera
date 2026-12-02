import {Descriptions} from 'antd';
import type {Pose, Sun} from '../api';
import {metresShown, sunShown} from '../settings';

const PLACE_DECIMALS = 5;
const FACTS_IN_A_ROW = 3;

export function PoseFacts({pose, sun}: {pose: Pose; sun: Sun | null}) {
  return (
    <Descriptions
      size="small"
      colon={false}
      column={FACTS_IN_A_ROW}
      layout="vertical"
      items={[
        {
          key: 'latitude',
          label: 'Latitude',
          children: `${pose.latitude_deg.toFixed(PLACE_DECIMALS)}°`,
        },
        {
          key: 'longitude',
          label: 'Longitude',
          children: `${pose.longitude_deg.toFixed(PLACE_DECIMALS)}°`,
        },
        {key: 'height', label: 'Height', children: metresShown(pose.agl_m)},
        {
          key: 'heading',
          label: 'Heading',
          children: `${Math.round(pose.yaw_deg)}°`,
        },
        {key: 'roll', label: 'Roll', children: `${Math.round(pose.roll_deg)}°`},
        {
          key: 'pitch',
          label: 'Pitch',
          children: `${Math.round(pose.pitch_deg)}°`,
        },
        ...(sun === null
          ? []
          : [
              {
                key: 'sun',
                label: 'Sun',
                children: sunShown(sun.elevation_deg, sun.azimuth_deg),
              },
            ]),
      ]}
    />
  );
}
