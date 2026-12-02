import {Alert, Flex, Spin, Typography} from 'antd';
import type {Frame} from '../hooks/useFrame';
import {PoseFacts} from './PoseFacts';

type Props = {frame: Frame; whileThereIsNoFrame: string};

export function CameraView({frame, whileThereIsNoFrame}: Props) {
  return (
    <Flex vertical gap="medium">
      <div className="frame">
        {frame.pictureAddress === null ? (
          <Flex vertical align="center" gap="small">
            <Spin />
            <Typography.Text className="frame-note">
              {whileThereIsNoFrame}
            </Typography.Text>
          </Flex>
        ) : (
          <img
            src={frame.pictureAddress}
            alt="The frame the camera draws at this pose"
          />
        )}
      </div>
      {frame.trouble !== null && (
        <Alert type="error" showIcon title={frame.trouble} />
      )}
      {frame.pose !== null && <PoseFacts pose={frame.pose} sun={frame.sun} />}
    </Flex>
  );
}
