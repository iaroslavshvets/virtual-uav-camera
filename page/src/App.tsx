import {Alert, ConfigProvider, Empty, Layout} from 'antd';
import {useCallback, useState} from 'react';
import {CreateWorld} from './components/CreateWorld';
import {LiveFlight} from './components/LiveFlight';
import {OpenWorld} from './components/OpenWorld';
import {TopBar} from './components/TopBar';
import type {View} from './components/ViewChoice';
import {ViewChoice} from './components/ViewChoice';
import {Workspace} from './components/Workspace';
import {WorldChoice} from './components/WorldChoice';
import {useWorlds} from './hooks/useWorlds';
import {LIGHT_THEME} from './theme';

export function App() {
  const {worlds, trouble, relist} = useWorlds();
  const [chosen, setChosen] = useState<string | null>(null);
  const [view, setView] = useState<View>('planned');
  const listed = worlds ?? [];
  const worldShown = listed.some(world => world.name === chosen)
    ? chosen
    : (listed[0]?.name ?? null);

  const openTheCreated = useCallback(
    async (world: string) => {
      await relist();
      setChosen(world);
    },
    [relist],
  );

  return (
    <ConfigProvider theme={LIGHT_THEME}>
      <Layout className="page">
        <TopBar>
          <ViewChoice view={view} onChoose={setView} />
          {view === 'planned' && (
            <WorldChoice
              worlds={listed}
              chosen={worldShown}
              onChoose={setChosen}
            />
          )}
          <CreateWorld onCreated={openTheCreated} />
        </TopBar>
        <Layout.Content className="page-content">
          {trouble !== null && <Alert type="error" showIcon title={trouble} />}
          {view === 'live' && <LiveFlight worlds={listed} />}
          {view === 'planned' && worlds !== null && worldShown === null && (
            <Empty description="There is no world here yet. Create one from a route's waypoints file." />
          )}
          {view === 'planned' && worldShown !== null && (
            <OpenWorld key={worldShown} name={worldShown}>
              {world => (
                <Workspace world={world} onWorldMade={openTheCreated} />
              )}
            </OpenWorld>
          )}
        </Layout.Content>
      </Layout>
    </ConfigProvider>
  );
}
