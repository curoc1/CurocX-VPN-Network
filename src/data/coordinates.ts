import { Vector3 } from 'three';
export const EARTH_RADIUS = 2;

/** Fixed globe convention: +X = Greenwich, +Y = north, -Z = east (90°E).
 * With a north-up camera outside the globe, east projects screen-right. */
export function latLonToVector(lat: number, lon: number, radius = EARTH_RADIUS): Vector3 {
  const latitude = lat * Math.PI / 180;
  const longitude = lon * Math.PI / 180;
  return new Vector3(
    radius * Math.cos(latitude) * Math.cos(longitude),
    radius * Math.sin(latitude),
    -radius * Math.cos(latitude) * Math.sin(longitude),
  );
}

export function vectorToLatLon(point: { x: number; y: number; z: number }): { lat: number; lon: number } {
  const length = Math.hypot(point.x, point.y, point.z);
  if (length === 0) return { lat: 0, lon: 0 };
  return {
    lat: Math.asin(Math.max(-1, Math.min(1, point.y / length))) * 180 / Math.PI,
    lon: Math.atan2(-point.z, point.x) * 180 / Math.PI,
  };
}

