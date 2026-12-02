import {Typography} from 'antd';
import type {MouseEvent} from 'react';
import {useEffect, useMemo, useRef} from 'react';
import type {Pose, World} from '../api';
import {overviewAddress} from '../api';
import {useOverview} from '../hooks/useOverview';
import {useWidthOf} from '../hooks/useWidthOf';
import {drawMap} from '../mapDrawing';
import type {Size} from '../route';
import {onTheMap, shareOfTheRouteNearest} from '../route';

const TALLEST_MAP_PX = 520;

type Props = {
  world: World;
  pose: Pose | null;
  onMoveAlong?: (along: number) => void;
};

function mapSizeWithin(widthPx: number, overview: HTMLImageElement): Size {
  const tallness = overview.naturalHeight / overview.naturalWidth;
  const height = Math.round(Math.min(widthPx * tallness, TALLEST_MAP_PX));
  return {width: Math.round(height / tallness), height};
}

export function WorldMap({world, pose, onMoveAlong}: Props) {
  const around = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const overview = useOverview(overviewAddress(world.name));
  const widthPx = useWidthOf(around);
  const map = useMemo(
    () => (overview === null ? null : mapSizeWithin(widthPx, overview)),
    [overview, widthPx],
  );
  const pixelsPerPoint = window.devicePixelRatio || 1;

  useEffect(() => {
    const paint = canvas.current?.getContext('2d');
    if (!paint || overview === null || map === null) {
      return;
    }
    paint.setTransform(pixelsPerPoint, 0, 0, pixelsPerPoint, 0, 0);
    drawMap(
      paint,
      overview,
      map,
      world.route.map(place => onTheMap(world.bounds, map, place)),
      pose && {
        at: onTheMap(world.bounds, map, [
          pose.latitude_deg,
          pose.longitude_deg,
        ]),
        headingDeg: pose.yaw_deg,
      },
    );
  }, [overview, map, pixelsPerPoint, world, pose]);

  const moveToTheClick =
    onMoveAlong &&
    ((click: MouseEvent<HTMLCanvasElement>) => {
      const canvasShown = click.currentTarget.getBoundingClientRect();
      onMoveAlong(
        shareOfTheRouteNearest(
          world.route.map(place => onTheMap(world.bounds, canvasShown, place)),
          {
            x: click.clientX - canvasShown.left,
            y: click.clientY - canvasShown.top,
          },
        ),
      );
    });

  return (
    <div ref={around} className="world-map">
      <canvas
        ref={canvas}
        aria-label="The world's imagery with its route"
        width={(map?.width ?? 0) * pixelsPerPoint}
        height={(map?.height ?? 0) * pixelsPerPoint}
        style={map ? {width: map.width, height: map.height} : undefined}
        className={moveToTheClick && 'takes-clicks'}
        onClick={moveToTheClick}
      />
      {moveToTheClick && (
        <Typography.Text type="secondary">
          Click the map to move the aircraft to the nearest place on the route.
        </Typography.Text>
      )}
    </div>
  );
}
