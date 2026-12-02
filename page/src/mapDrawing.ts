import type {Point, Size} from './route';
import {ACCENT_COLOUR} from './theme';

const ROUTE_COLOUR = ACCENT_COLOUR;
const ROUTE_CASING = '#ffffff';
const ROUTE_WIDTH_PX = 2.5;
const ROUTE_CASING_WIDTH_PX = 5;
const AIRCRAFT_NOSE_PX = 11;
const WING_TIP_ACROSS = 0.7;
const WING_TIP_BEHIND = 0.8;
const TAIL_NOTCH_BEHIND = 0.35;
const AIRCRAFT_OUTLINE_PX = 2;
const DEGREES_PER_HALF_TURN = 180;

export type AircraftOnTheMap = {at: Point; headingDeg: number};

function strokeRoute(
  paint: CanvasRenderingContext2D,
  route: Point[],
  colour: string,
  widthPx: number,
): void {
  paint.beginPath();
  route.forEach(({x, y}, place) => {
    if (place === 0) {
      paint.moveTo(x, y);
    } else {
      paint.lineTo(x, y);
    }
  });
  paint.strokeStyle = colour;
  paint.lineWidth = widthPx;
  paint.lineJoin = 'round';
  paint.stroke();
}

function fillAircraft(
  paint: CanvasRenderingContext2D,
  {at, headingDeg}: AircraftOnTheMap,
): void {
  const nose = AIRCRAFT_NOSE_PX;
  paint.save();
  paint.translate(at.x, at.y);
  paint.rotate((headingDeg * Math.PI) / DEGREES_PER_HALF_TURN);
  paint.beginPath();
  paint.moveTo(0, -nose);
  paint.lineTo(nose * WING_TIP_ACROSS, nose * WING_TIP_BEHIND);
  paint.lineTo(0, nose * TAIL_NOTCH_BEHIND);
  paint.lineTo(-nose * WING_TIP_ACROSS, nose * WING_TIP_BEHIND);
  paint.closePath();
  paint.fillStyle = ROUTE_COLOUR;
  paint.strokeStyle = ROUTE_CASING;
  paint.lineWidth = AIRCRAFT_OUTLINE_PX;
  paint.fill();
  paint.stroke();
  paint.restore();
}

export function drawMap(
  paint: CanvasRenderingContext2D,
  overview: CanvasImageSource,
  map: Size,
  route: Point[],
  aircraft: AircraftOnTheMap | null,
): void {
  paint.drawImage(overview, 0, 0, map.width, map.height);
  strokeRoute(paint, route, ROUTE_CASING, ROUTE_CASING_WIDTH_PX);
  strokeRoute(paint, route, ROUTE_COLOUR, ROUTE_WIDTH_PX);
  if (aircraft !== null) {
    fillAircraft(paint, aircraft);
  }
}
