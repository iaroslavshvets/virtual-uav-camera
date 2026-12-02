import {Alert, Card, Col, Flex, Row, Typography} from 'antd';
import type {ListedWorld} from '../api';
import {useLiveFlight} from '../hooks/useLiveFlight';
import {CameraView} from './CameraView';
import {OpenWorld} from './OpenWorld';
import {WorldFacts} from './WorldFacts';
import {WorldMap} from './WorldMap';

const BETWEEN_PANELS_PX = 16;
const WHOLE_ROW = 24;
const CAMERA_SHARE_OF_A_WIDE_ROW = 14;
const WORLD_SHARE_OF_A_WIDE_ROW = 10;

export function LiveFlight({worlds}: {worlds: ListedWorld[]}) {
  const {frame, world: flown, sending} = useLiveFlight();
  const worldFlown = flown && worlds.find(world => world.name === flown);

  return (
    <Flex vertical gap={BETWEEN_PANELS_PX}>
      {!sending && (
        <Alert
          type="info"
          showIcon
          title="No flight is sending its camera here"
          description={
            <>
              Serve a camera with{' '}
              <Typography.Text code>
                virtual-uav-camera camera --world WORLD --live-view{' '}
                {window.location.origin}
              </Typography.Text>
            </>
          }
        />
      )}
      <Row gutter={[BETWEEN_PANELS_PX, BETWEEN_PANELS_PX]}>
        <Col xs={WHOLE_ROW} xl={CAMERA_SHARE_OF_A_WIDE_ROW}>
          <Card title="Camera">
            <CameraView
              frame={frame}
              whileThereIsNoFrame="Waiting for a flight's first frame."
            />
          </Card>
        </Col>
        <Col xs={WHOLE_ROW} xl={WORLD_SHARE_OF_A_WIDE_ROW}>
          <Card title="World">
            {worldFlown ? (
              <OpenWorld key={worldFlown.name} name={worldFlown.name}>
                {world => (
                  <Flex vertical gap={BETWEEN_PANELS_PX}>
                    <WorldMap world={world} pose={frame.pose} />
                    <WorldFacts world={world} />
                  </Flex>
                )}
              </OpenWorld>
            ) : (
              <Typography.Text type="secondary">
                {flown
                  ? "The flight's world is not among the worlds here, so there is no map of it."
                  : 'The camera did not say which world it draws.'}
              </Typography.Text>
            )}
          </Card>
        </Col>
      </Row>
    </Flex>
  );
}
