import { Vector3 } from 'three';
import { feature, mesh } from 'topojson-client';
import type { Topology, GeometryCollection } from 'topojson-specification';
import type { Feature, FeatureCollection, MultiPolygon, Polygon, Position } from 'geojson';
import topologySource from '../../public/data/countries-50m.json';
import { getCountry } from './geographyInfo';
import type { Country } from './geographyInfo';
export * from './geographyInfo';

import { EARTH_RADIUS, latLonToVector, vectorToLatLon } from './coordinates';
export { EARTH_RADIUS, latLonToVector, vectorToLatLon } from './coordinates';

export type CountryFeature = Feature<Polygon | MultiPolygon, { name: string }>;
export type CountryPolygon = Position[][];

const topology = topologySource as unknown as Topology<{ countries: GeometryCollection }>;
let featuresCache: CountryFeature[] | undefined;

export function getCountryFeatures(): CountryFeature[] {
  if (!featuresCache) {
    featuresCache = (feature(topology, topology.objects.countries) as FeatureCollection<Polygon | MultiPolygon, { name: string }>).features;
  }
  return featuresCache;
}

/** Data is bundled locally; no network request or API key is needed. */
export async function loadGeoData(): Promise<CountryFeature[]> { return getCountryFeatures(); }

export function countryPolygons(country: CountryFeature): CountryPolygon[] {
  return country.geometry.type === 'Polygon' ? [country.geometry.coordinates] : country.geometry.coordinates;
}

/** Unwrap each ring continuously, so polygons at ±180° do not cross the entire map. */
export function unwrapRing(ring: Position[]): [number, number][] {
  const result: [number, number][] = [];
  for (const coordinate of ring) {
    let longitude = coordinate[0];
    if (result.length) {
      const previous = result[result.length - 1][0];
      while (longitude - previous > 180) longitude -= 360;
      while (longitude - previous < -180) longitude += 360;
    }
    result.push([longitude, coordinate[1]]);
  }
  return result;
}

function pointInRing(lat: number, lon: number, ring: Position[]): boolean {
  if (ring.length < 3) return false;
  const points = unwrapRing(ring);
  let minX = Infinity, maxX = -Infinity;
  for (const [x] of points) { minX = Math.min(minX, x); maxX = Math.max(maxX, x); }
  const midpoint = (minX + maxX) * 0.5;
  const x = lon + 360 * Math.round((midpoint - lon) / 360);
  if (x < minX || x > maxX) return false;
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [xi, yi] = points[i], [xj, yj] = points[j];
    // An exact border hit is a valid hit, with deterministic source-order ownership.
    const cross = (x - xi) * (yj - yi) - (lat - yi) * (xj - xi);
    if (Math.abs(cross) < 1e-9 && x >= Math.min(xi, xj) && x <= Math.max(xi, xj) && lat >= Math.min(yi, yj) && lat <= Math.max(yi, yj)) return true;
    if ((yi > lat) !== (yj > lat) && x < (xj - xi) * (lat - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

export function containsLatLon(country: CountryFeature, lat: number, lon: number): boolean {
  return countryPolygons(country).some(polygon =>
    pointInRing(lat, lon, polygon[0]) && !polygon.slice(1).some(hole => pointInRing(lat, lon, hole)),
  );
}

// Latitude bounds are invariant at the dateline and cheaply discard most features.
let boundedFeatures: { country: CountryFeature; minLat: number; maxLat: number }[] | undefined;
export function findCountryAt(lat: number, lon: number): Country | undefined {
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90) return undefined;
  boundedFeatures ??= getCountryFeatures().map(country => {
    let minLat = 90, maxLat = -90;
    for (const polygon of countryPolygons(country)) for (const ring of polygon) for (const [, y] of ring) {
      minLat = Math.min(minLat, y); maxLat = Math.max(maxLat, y);
    }
    return { country, minLat, maxLat };
  });
  const match = boundedFeatures.find(({ country, minLat, maxLat }) =>
    lat >= minLat && lat <= maxLat && containsLatLon(country, lat, lon),
  );
  return match ? getCountry(String(match.country.id)) : undefined;
}

/** Natural Earth topology edges: shared boundaries are emitted once. */
export function getBorderLines(): Position[][] {
  return mesh(topology, topology.objects.countries).coordinates;
}

/** Only coastlines, suitable for the slightly brighter outer line weight. */
export function getCoastLines(): Position[][] {
  return mesh(topology, topology.objects.countries, (a, b) => a === b).coordinates;
}
