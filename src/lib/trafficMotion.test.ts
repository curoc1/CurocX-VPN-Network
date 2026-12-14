import { Vector3 } from 'three';
import { describe, expect, it } from 'vitest';
import { latLonToVector, vectorToLatLon } from '../data/coordinates';
import { parseTrafficEnvelope } from '../data/liveTraffic';
import type { AircraftRecord, ShipRecord } from '../data/traffic';
import { compassTangent, EARTH_MEAN_RADIUS_M, groundSpeed, sampleTrafficMotion, updateTrafficMotion } from './trafficMotion';
import { mergeReports } from './worldTraffic';

const now = Date.parse('2026-12-13T10:00:00Z');
const timestamp = (seconds: number) => new Date(now + seconds * 1000).toISOString();
const provenance = { status: 'delayed' as const, source: 'Test fixture', url: 'https://example.test', retrievedAt: timestamp(0) };
const vessel = (values: Partial<ShipRecord> = {}): ShipRecord => ({
  id: '271234567', name: 'Test vessel', lat: 0, lon: 0, altitudeKm: 0, observedAt: timestamp(0),
  heading: 0, course: 90, speedKnots: 20, provenance, ...values,
});
const aircraft = (values: Partial<AircraftRecord> = {}): AircraftRecord => ({
  id: 'abc123', name: 'Test aircraft', lat: 0, lon: 0, altitudeKm: 10, observedAt: timestamp(0),
  heading: null, course: 90, speedMps: 250, provenance, ...values,
});

function sample(track: ReturnType<typeof updateTrafficMotion>, seconds: number) {
  const normal = new Vector3(), heading = new Vector3();
  const altitude = sampleTrafficMotion(track, now + seconds * 1000, normal, heading);
  return { normal, heading, altitude, ...vectorToLatLon(normal) };
}

describe('traffic source fields', () => {
  it('keeps AIS heading, ground course and knots separate', () => {
    const vesselInfo = [{ ...vessel(), heading: 12, course: 75, speedKnots: 12 }];
    const result = parseTrafficEnvelope({ data: vesselInfo, source: 'Open Waters', count: 1, retrievedAt: timestamp(0) }, 'vessels', new Date(now));
    expect(result?.data?.[0]).toMatchObject({ heading: 12, course: 75, speedKnots: 12 });
    expect(groundSpeed(result!.data![0])).toBeCloseTo(12 * 1852 / 3600, 10);
  });

  it('interprets the legacy OpenSky heading as its ground track and preserves aviation m/s', () => {
    const result = parseTrafficEnvelope({ data: [{ ...aircraft(), id: 'ABC123', heading: 97, course: undefined }],
      retrievedAt: timestamp(0), count: 1, source: 'OpenSky Network' }, 'aircraft', new Date(now));
    expect(result?.data?.[0]).toMatchObject({ id: 'abc123', heading: null, course: 97, speedMps: 250 });
    expect(groundSpeed(result!.data![0])).toBe(250);
  });

  it('rejects unknown AIS bearings and prefers the precise regional fix during a short tile age discrepancy', () => {
    const result = parseTrafficEnvelope({ data: [{ ...vessel(), heading: 511, course: 360 }],
      retrievedAt: timestamp(0), count: 1, source: 'Open Waters' }, 'vessels', new Date(now));
    expect(result?.data?.[0]).toMatchObject({ heading: null, course: null });
    const coarse = vessel({ positionAccuracyM: 3200 });
    const precise = vessel({ observedAt: timestamp(-8) });
    expect(mergeReports([coarse], [precise])).toEqual([precise]);
    expect(mergeReports([coarse], [{ ...precise, observedAt: timestamp(-25) }])).toEqual([coarse]);
  });
});

describe('traffic scene motion', () => {
  it('uses the spherical north/east tangent and keeps a distinct nose direction', () => {
    expect(compassTangent(0, 0, 0).distanceTo(new Vector3(0, 1, 0))).toBeCloseTo(0, 10);
    expect(compassTangent(0, 0, 90).distanceTo(new Vector3(0, 0, -1))).toBeCloseTo(0, 10);
    const northPole = latLonToVector(89.999, 177, 1);
    expect(compassTangent(89.999, 177, 113).dot(northPole)).toBeCloseTo(0, 10);
    const pose = sample(updateTrafficMotion(undefined, vessel(), now), 10);
    expect(pose.lon * Math.PI / 180 * EARTH_MEAN_RADIUS_M).toBeCloseTo(20 * 1852 / 3600 * 10, 4);
    expect(pose.heading.distanceTo(new Vector3(0, 1, 0))).toBeCloseTo(0, 10);
    expect(pose.heading.dot(pose.normal)).toBeCloseTo(0, 10);
  });

  it('bounds extrapolation, freezes it without rewinding, and leaves old first fixes at their measured location', () => {
    const track = updateTrafficMotion(undefined, aircraft(), now);
    expect(sample(track, 2).lon).toBeGreaterThan(0);
    expect(sample(track, 220).lon).toBeCloseTo(sample(track, 20).lon, 10);
    expect(sample(track, 30).lon * Math.PI / 180 * EARTH_MEAN_RADIUS_M).toBeCloseTo(5000, 4);
    const old = updateTrafficMotion(undefined, aircraft({ observedAt: timestamp(-180) }), now);
    expect(sample(old, 20).lon).toBeCloseTo(0, 10);
  });

  it('leaves stationary and heading-only observations at their fixes', () => {
    const headingOnly = updateTrafficMotion(undefined, vessel({ course: null, heading: 285 }), now);
    expect(sample(headingOnly, 30).lon).toBeCloseTo(0, 10);
    expect(sample(headingOnly, 30).heading.length()).toBeCloseTo(1, 10);
    const missing = updateTrafficMotion(undefined, aircraft({ speedMps: null, course: null }), now);
    expect(sample(missing, 10).heading.length()).toBe(0);
    const anchored = updateTrafficMotion(undefined, vessel({ speedKnots: 0 }), now);
    expect(sample(anchored, 40).lon).toBeCloseTo(0, 10);
  });

  it('smooths successive measured reports across the dateline and snaps incompatible jumps', () => {
    const start = updateTrafficMotion(undefined, aircraft({ lon: 179.99, speedMps: null }), now);
    const update = updateTrafficMotion(start, aircraft({ lon: -179.99, speedMps: null, observedAt: timestamp(10) }), now + 10000);
    expect(sample(update, 10).lon).toBeCloseTo(179.99, 5);
    expect(Math.abs(sample(update, 10.7).lon)).toBeCloseTo(180, 5);
    expect(sample(update, 12).lon).toBeCloseTo(-179.99, 5);
    expect(updateTrafficMotion(update, start.record, now + 12000)).toBe(update);
    const jump = updateTrafficMotion(update, aircraft({ lon: -170, speedMps: null, observedAt: timestamp(11) }), now + 11000);
    expect(sample(jump, 11).lon).toBeCloseTo(-170, 5);
  });

  it('applies a same-epoch coordinate refinement without animating across a tile cell', () => {
    const coarse = updateTrafficMotion(undefined, vessel({ lon: 1, positionAccuracyM: 3200, speedKnots: 0 }), now);
    const refined = updateTrafficMotion(coarse, vessel({ lon: 1.02, observedAt: timestamp(-5), speedKnots: 0 }), now);
    expect(refined.transition).toBeUndefined();
    expect(sample(refined, 0).lon).toBeCloseTo(1.02, 10);
  });
});
