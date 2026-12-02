import {Descriptions} from 'antd';
import type {World} from '../api';
import {kilometresShown, metresShown} from '../settings';

const FACTS_IN_A_ROW = 1;

function daysShown(days: string[]): string {
  return days.length > 0 ? days.join(', ') : 'not stated';
}

export function WorldFacts({world}: {world: World}) {
  const {imagery, terrain, season, settings} = world.record;
  const {camera, flight} = settings;
  const sharper = imagery.sharper;
  return (
    <Descriptions
      size="small"
      colon={false}
      column={FACTS_IN_A_ROW}
      items={[
        ...(season === null
          ? []
          : [
              {
                key: 'season',
                label: 'Season shown',
                children: `${season.taken}, by Sentinel-2 (asked for ${season.asked})`,
              },
            ]),
        {
          key: 'source',
          label: 'Imagery',
          children: `${imagery.address ?? 'Esri World Imagery Wayback'}, credited to ${imagery.credit}`,
        },
        ...(imagery.release === undefined
          ? []
          : [
              {
                key: 'taken',
                label: 'Pictures taken',
                children: daysShown(imagery.taken ?? []),
              },
              {
                key: 'current',
                label: 'Current picture taken',
                children: daysShown(imagery.current_picture_taken ?? []),
              },
              {
                key: 'release',
                label: 'Imagery release',
                children: `${imagery.published} (number ${imagery.release})`,
              },
            ]),
        {
          key: 'imagery',
          label: 'Imagery tiles',
          children: `${imagery.tiles}, zoom ${imagery.zoom}`,
        },
        ...(sharper.length === 0
          ? []
          : [
              {
                key: 'sharper',
                label: 'Sharper imagery',
                children: sharper
                  .map(
                    level =>
                      `zoom ${level.zoom} below ${metresShown(level.seen_from_below_agl_m)} (${level.tiles} tiles)`,
                  )
                  .join(', '),
              },
            ]),
        {
          key: 'terrain',
          label: 'Terrain tiles',
          children: `${terrain.tiles}, zoom ${terrain.zoom}`,
        },
        {
          key: 'route',
          label: 'Route',
          children: `${kilometresShown(world.length_m)}, ${world.route.length} places`,
        },
        {
          key: 'camera',
          label: 'Camera',
          children: `${camera.field_of_view_deg}° field of view, tilted ${camera.tilt_down_from_horizontal_deg}° down, ${camera.width_px} by ${camera.height_px} pixels`,
        },
        {
          key: 'flight',
          label: 'Flight',
          children:
            `up to ${metresShown(flight.off_route_m)} off the route, rolled up to ${flight.largest_roll_deg}°` +
            (flight.ground_around_the_view_m === null
              ? ''
              : `, ${metresShown(flight.ground_around_the_view_m)} around the view`),
        },
      ]}
    />
  );
}
