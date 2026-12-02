import type {Bounds, Place} from './api';

export type Point = {x: number; y: number};
export type Size = {width: number; height: number};

export function onTheMap(bounds: Bounds, map: Size, place: Place): Point {
  const [latitude, longitude] = place;
  return {
    x: ((longitude - bounds.west) / (bounds.east - bounds.west)) * map.width,
    y: ((bounds.north - latitude) / (bounds.north - bounds.south)) * map.height,
  };
}

function shareOfTheLegNearest(start: Point, end: Point, point: Point): number {
  const length = Math.hypot(end.x - start.x, end.y - start.y);
  if (length === 0) {
    return 0;
  }
  const along =
    ((point.x - start.x) * (end.x - start.x) +
      (point.y - start.y) * (end.y - start.y)) /
    length ** 2;
  return Math.min(1, Math.max(0, along));
}

export function shareOfTheRouteNearest(route: Point[], point: Point): number {
  let flown = 0;
  let nearest = {distance: Number.POSITIVE_INFINITY, flown: 0};
  route.slice(1).forEach((end, placeBefore) => {
    const start = route[placeBefore] as Point;
    const length = Math.hypot(end.x - start.x, end.y - start.y);
    const along = shareOfTheLegNearest(start, end, point);
    const distance = Math.hypot(
      point.x - (start.x + (end.x - start.x) * along),
      point.y - (start.y + (end.y - start.y) * along),
    );
    if (distance < nearest.distance) {
      nearest = {distance, flown: flown + length * along};
    }
    flown += length;
  });
  return flown === 0 ? 0 : nearest.flown / flown;
}
