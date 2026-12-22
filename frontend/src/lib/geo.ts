import type { Route } from "./types";

type LngLat = [number, number];

const R_MI = 3958.7613;
const rad = (d: number) => (d * Math.PI) / 180;

function haversineMi(a: LngLat, b: LngLat): number {
  const dLat = rad(b[1] - a[1]);
  const dLon = rad(b[0] - a[0]);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a[1])) * Math.cos(rad(b[1])) * Math.sin(dLon / 2) ** 2;
  return 2 * R_MI * Math.asin(Math.sqrt(h));
}

function cumulative(coords: LngLat[]): number[] {
  const out = [0];
  for (let i = 1; i < coords.length; i++) out.push(out[i - 1] + haversineMi(coords[i - 1], coords[i]));
  return out;
}

// The truck moves every animation frame; measure each route's line only once.
const cumCache = new WeakMap<Route, number[]>();
function routeMiles(route: Route): number[] {
  let cum = cumCache.get(route);
  if (!cum) cumCache.set(route, (cum = cumulative(route.geometry)));
  return cum;
}

function pointAt(coords: LngLat[], cum: number[], mile: number): LngLat {
  let k = 0;
  while (k < cum.length - 2 && cum[k + 1] < mile) k++;
  const seg = cum[k + 1] - cum[k] || 1;
  const f = Math.min(1, Math.max(0, (mile - cum[k]) / seg));
  const b = coords[Math.min(k + 1, coords.length - 1)];
  return [coords[k][0] + (b[0] - coords[k][0]) * f, coords[k][1] + (b[1] - coords[k][1]) * f];
}

/** Split a route's line at its checkpoints; each piece carries that checkpoint's risk. */
export function riskSegments(route: Route): GeoJSON.FeatureCollection {
  const coords = route.geometry;
  const cum = routeMiles(route);
  const features: GeoJSON.Feature[] = [];
  const cps = route.checkpoints;
  for (let i = 0; i < cps.length - 1; i++) {
    const from = cps[i].mile;
    const to = cps[i + 1].mile;
    const line: LngLat[] = [pointAt(coords, cum, from)];
    for (let k = 0; k < coords.length; k++) if (cum[k] > from && cum[k] < to) line.push(coords[k]);
    line.push(pointAt(coords, cum, to));
    features.push({
      type: "Feature",
      properties: { level: cps[i].risk.level },
      geometry: { type: "LineString", coordinates: line },
    });
  }
  return { type: "FeatureCollection", features };
}

/** Where the truck is `hours` after departure, interpolated between checkpoints. */
export function truckPosition(route: Route, hours: number): LngLat | null {
  const cps = route.checkpoints;
  if (!cps.length || hours < 0 || hours > cps[cps.length - 1].hours_from_departure) return null;
  let i = 0;
  while (i < cps.length - 2 && cps[i + 1].hours_from_departure < hours) i++;
  const a = cps[i];
  const b = cps[i + 1] ?? a;
  const span = b.hours_from_departure - a.hours_from_departure || 1;
  const f = (hours - a.hours_from_departure) / span;
  const mile = a.mile + (b.mile - a.mile) * f;
  return pointAt(route.geometry, routeMiles(route), mile);
}

export function bounds(routes: Route[]): [LngLat, LngLat] {
  let minX = 180, minY = 90, maxX = -180, maxY = -90;
  for (const r of routes)
    for (const [x, y] of r.geometry) {
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
    }
  return [[minX, minY], [maxX, maxY]];
}
