import {Flex, Layout, Typography} from 'antd';
import type {ReactNode} from 'react';

export function TopBar({children}: {children: ReactNode}) {
  return (
    <Layout.Header className="top-bar">
      <Typography.Title level={1} className="top-bar-title">
        Virtual UAV camera
      </Typography.Title>
      <Flex align="center" gap="small" wrap>
        {children}
      </Flex>
    </Layout.Header>
  );
}
