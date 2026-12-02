import {Button} from 'antd';
import type {Flight} from '../settings';
import {
  HEIGHT_AS_PLANNED,
  kilometresShown,
  metresShown,
  signedDegreesShown,
} from '../settings';
import type {SettingRange} from './SettingSlider';
import {SettingSlider} from './SettingSlider';

const SHARE_OF_THE_ROUTE: SettingRange = {min: 0, max: 1, step: 0.001};
const HEIGHT_M: SettingRange = {min: 30, max: 1500, step: 5};
const TURNED_DEG: SettingRange = {min: -180, max: 180, step: 1};
const ROLL_DEG: SettingRange = {min: -45, max: 45, step: 1};
const PITCH_DEG: SettingRange = {min: -30, max: 30, step: 1};

type Props = {
  flight: Flight;
  routeLengthM: number;
  plannedHeightM: number | null;
  onChange: (flight: Flight) => void;
};

export function FlightControls({
  flight,
  routeLengthM,
  plannedHeightM,
  onChange,
}: Props) {
  const asPlanned = flight.heightM === HEIGHT_AS_PLANNED;
  const heightM = flight.heightM ?? plannedHeightM ?? HEIGHT_M.min;
  return (
    <>
      <SettingSlider
        {...SHARE_OF_THE_ROUTE}
        label="Along the route"
        shown={kilometresShown(flight.along * routeLengthM)}
        value={flight.along}
        onChange={along => onChange({...flight, along})}
      />
      <SettingSlider
        {...HEIGHT_M}
        label="Height above ground"
        shown={
          asPlanned ? `planned, ${metresShown(heightM)}` : metresShown(heightM)
        }
        value={heightM}
        onChange={set => onChange({...flight, heightM: set})}
        beside={
          <Button
            size="small"
            disabled={asPlanned}
            onClick={() => onChange({...flight, heightM: HEIGHT_AS_PLANNED})}
          >
            As planned
          </Button>
        }
      />
      <SettingSlider
        {...TURNED_DEG}
        label="Turned off the route"
        shown={signedDegreesShown(flight.turnedDeg)}
        value={flight.turnedDeg}
        onChange={turnedDeg => onChange({...flight, turnedDeg})}
      />
      <SettingSlider
        {...ROLL_DEG}
        label="Roll"
        shown={signedDegreesShown(flight.rollDeg)}
        value={flight.rollDeg}
        onChange={rollDeg => onChange({...flight, rollDeg})}
      />
      <SettingSlider
        {...PITCH_DEG}
        label="Pitch"
        shown={signedDegreesShown(flight.pitchDeg)}
        value={flight.pitchDeg}
        onChange={pitchDeg => onChange({...flight, pitchDeg})}
      />
    </>
  );
}
