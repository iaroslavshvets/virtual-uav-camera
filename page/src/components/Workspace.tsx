import {Alert, Button, Card, Col, Divider, Flex, Row} from 'antd';
import {useMemo, useState} from 'react';
import type {World} from '../api';
import {frameAddress, startedCreationLike} from '../api';
import {useCreation} from '../hooks/useCreation';
import {useFrame} from '../hooks/useFrame';
import {
  FLIGHT_AT_ITS_PLANNED_START,
  lookOf,
  lookWritten,
  todayInUtc,
} from '../settings';
import {CameraView} from './CameraView';
import {ConditionControls} from './ConditionControls';
import {FlightControls} from './FlightControls';
import {SensorControls} from './SensorControls';
import {WorldFacts} from './WorldFacts';
import {WorldMap} from './WorldMap';

const BETWEEN_PANELS_PX = 16;
const WHOLE_ROW = 24;
const HALF_ROW = 12;
const CAMERA_SHARE_OF_A_WIDE_ROW = 10;
const CONTROLS_SHARE_OF_A_WIDE_ROW = 6;
const WORLD_SHARE_OF_A_WIDE_ROW = 8;

type Props = {world: World; onWorldMade: (world: string) => void};

export function Workspace({world, onWorldMade}: Props) {
  const ownLook = useMemo(
    () => lookOf(world.record.settings),
    [world.record.settings],
  );
  const [flight, setFlight] = useState(FLIGHT_AT_ITS_PLANNED_START);
  const [look, setLook] = useState(ownLook);
  const tried = lookWritten(look);
  const triedIsOwn =
    JSON.stringify(tried) === JSON.stringify(lookWritten(ownLook));
  const frame = useFrame(frameAddress(world.name, flight, tried));
  const creation = useCreation(onWorldMade);

  return (
    <Row gutter={[BETWEEN_PANELS_PX, BETWEEN_PANELS_PX]}>
      <Col xs={WHOLE_ROW} xl={CAMERA_SHARE_OF_A_WIDE_ROW}>
        <Card title="Camera">
          <CameraView
            frame={frame}
            whileThereIsNoFrame="Drawing the first frame of this world takes a few seconds."
          />
        </Card>
      </Col>
      <Col xs={WHOLE_ROW} md={HALF_ROW} xl={CONTROLS_SHARE_OF_A_WIDE_ROW}>
        <Flex vertical gap={BETWEEN_PANELS_PX}>
          <Card title="Flight">
            <FlightControls
              flight={flight}
              routeLengthM={world.length_m}
              plannedHeightM={frame.pose?.agl_m ?? null}
              onChange={setFlight}
            />
          </Card>
          <Card
            title="Look"
            className="look"
            extra={
              <Button
                size="small"
                disabled={triedIsOwn}
                onClick={() => setLook(ownLook)}
              >
                World's own look
              </Button>
            }
          >
            <ConditionControls
              conditions={look.conditions}
              lightStartsOn={world.record.season?.taken ?? todayInUtc()}
              onChange={conditions => setLook({...look, conditions})}
            />
            <Divider size="small" />
            <SensorControls
              sensor={look.sensor}
              onChange={sensor => setLook({...look, sensor})}
            />
            <Divider size="small" />
            <Flex vertical gap="small">
              <Button
                block
                disabled={triedIsOwn}
                loading={creation.running}
                onClick={() =>
                  creation.start('Starting the new world', () =>
                    startedCreationLike(world.name, tried),
                  )
                }
              >
                New world with this look
              </Button>
              {creation.said !== null && (
                <Alert type="info" showIcon title={creation.said} />
              )}
              {creation.trouble !== null && (
                <Alert type="error" showIcon title={creation.trouble} />
              )}
            </Flex>
          </Card>
        </Flex>
      </Col>
      <Col xs={WHOLE_ROW} md={HALF_ROW} xl={WORLD_SHARE_OF_A_WIDE_ROW}>
        <Card title="World">
          <Flex vertical gap={BETWEEN_PANELS_PX}>
            <WorldMap
              world={world}
              pose={frame.pose}
              onMoveAlong={along => setFlight(set => ({...set, along}))}
            />
            <WorldFacts world={world} />
          </Flex>
        </Card>
      </Col>
    </Row>
  );
}
