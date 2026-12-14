import { Vector3 } from 'three';
import { latLonToVector, vectorToLatLon } from '../data/coordinates';
import type { TrafficRecord } from '../data/liveTraffic';

export const EARTH_MEAN_RADIUS_M = 6_371_000;
export const METRES_PER_SECOND_PER_KNOT = 1852 / 3600;
export const PRECISE_FIX_GRACE_MS = 15_000;
const MIN_SPEED = .15;

interface Transition {
  start: number;
  end: number;
  position: Vector3;
  heading: Vector3;
  altitudeKm: number;
}

export interface TrafficMotion {
  record: TrafficRecord;
  observed: number;
  normal: Vector3;
  course: Vector3;
  heading: Vector3;
  speed: number | null;
  predictionEnd: number;
  animationEnd: number;
  transition?: Transition;
}

export function positionAccuracy(r: TrafficRecord) {
  return 'speedKnots' in r ? r.positionAccuracyM ?? 0 : 0;
}

export function groundSpeed(r: TrafficRecord) {
  return 'speedMps' in r ? r.speedMps : r.speedKnots === null ? null : r.speedKnots * METRES_PER_SECOND_PER_KNOT;
}

/** Local true-north bearing in the globe's +Y north, -Z east coordinate system. */
export function compassTangent(lat: number, lon: number, bearing: number | null) {
  if (bearing === null) return new Vector3();
  const radians = Math.PI / 180;
  const phi = lat * radians, lambda = lon * radians, angle = bearing * radians;
  const north = Math.cos(angle), east = Math.sin(angle);
  return new Vector3(
    -north * Math.sin(phi) * Math.cos(lambda) - east * Math.sin(lambda),
    north * Math.cos(phi),
    north * Math.sin(phi) * Math.sin(lambda) - east * Math.cos(lambda),
  );
}

/** Write unit-sphere position/tangent into reusable buffers, and return rendered altitude. */
export function sampleTrafficMotion(track: TrafficMotion, now: number, position: Vector3, heading: Vector3) {
  const seconds = Math.max(0, Math.min(now, track.predictionEnd) - track.observed) / 1000;
  const angle = seconds * (track.speed ?? 0) / EARTH_MEAN_RADIUS_M;
  const cos = Math.cos(angle), sin = Math.sin(angle);
  position.copy(track.normal).multiplyScalar(cos).addScaledVector(track.course, sin);
  // Parallel transport the reported nose as the ground course progresses along its great circle.
  const along = track.heading.dot(track.course);
  heading.copy(track.heading).addScaledVector(track.course, along * (cos - 1)).addScaledVector(track.normal, -along * sin);
  const { transition } = track;
  const targetAltitude = track.record.altitudeKm;
  if (!transition || now >= transition.end) return targetAltitude;

  const weight = Math.max(0, (now - transition.start) / (transition.end - transition.start));
  const ease = weight * weight * (3 - 2 * weight);
  // Normalized vector interpolation spans the short arc across the antimeridian and poles.
  position.multiplyScalar(ease).addScaledVector(transition.position, 1 - ease).normalize();
  if (heading.lengthSq() > .5 && transition.heading.lengthSq() > .5) {
    heading.multiplyScalar(ease).addScaledVector(transition.heading, 1 - ease);
  }
  heading.addScaledVector(position, -heading.dot(position));
  if (heading.lengthSq() > 1e-8) heading.normalize();
  else heading.set(0, 0, 0);
  return transition.altitudeKm + (targetAltitude - transition.altitudeKm) * ease;
}

export function updateTrafficMotion(previous: TrafficMotion | undefined, record: TrafficRecord, now: number): TrafficMotion {
  const observed = Date.parse(record.observedAt);
  const accuracy = positionAccuracy(record);
  const previousAccuracy = previous ? positionAccuracy(previous.record) : 0;
  const precisionImproved = accuracy < previousAccuracy && !!previous && previous.observed - observed <= PRECISE_FIX_GRACE_MS;
  if (previous && !precisionImproved && observed <= previous.observed) return previous;

  const air = 'speedMps' in record;
  const horizon = air ? 20_000 : 40_000;
  const age = Math.max(0, now - observed);
  const speed = groundSpeed(record);
  const normal = latLonToVector(record.lat, record.lon, 1);
  const course = compassTangent(record.lat, record.lon, record.course);
  const heading = compassTangent(record.lat, record.lon, record.heading ?? record.course);
  // A stale fix displayed for the first time stays at its measured position. Once motion starts, it freezes at the cap.
  const predictionEnd = age < horizon && speed !== null && speed >= MIN_SPEED && record.course !== null
    ? observed + horizon : observed;
  const track: TrafficMotion = { record, observed, normal, course, speed, heading, predictionEnd, animationEnd: predictionEnd };

  if (!previous || precisionImproved || age > (air ? 55_000 : 100_000)) return track;
  const interval = (observed - previous.observed) / 1000;
  if (interval <= 0 || interval > (air ? 130 : 180)) return track;
  // A low-resolution world tile can jump by kilometres when its cell changes.
  if (accuracy > 50 || previousAccuracy > 50) return track;

  const distance = previous.normal.angleTo(normal) * EARTH_MEAN_RADIUS_M;
  const reportedSpeed = Math.max(speed ?? 0, previous.speed ?? 0);
  const speedLimit = speed === null && previous.speed === null ? (air ? 650 : 55)
    : Math.min(air ? 650 : 55, Math.max(air ? 80 : 3, reportedSpeed * 1.65));
  if (distance > speedLimit * interval + (air ? 160 : 90)) return track;
  const start = new Vector3(), startHeading = new Vector3();
  const altitude = sampleTrafficMotion(previous, now, start, startHeading);
  const correctionDistance = start.angleTo(normal) * EARTH_MEAN_RADIUS_M;
  const headingChanged = startHeading.lengthSq() > .5 && heading.lengthSq() > .5 && startHeading.dot(heading) < .999;
  if (correctionDistance < (air ? 12 : 5) && Math.abs(altitude - record.altitudeKm) < .02 && !headingChanged) return track;
  const duration = Math.max(400, Math.min(air ? 6000 : 4500, interval * 140));
  track.transition = { start: now, end: now + duration, position: start, heading: startHeading, altitudeKm: altitude };
  track.animationEnd = Math.max(track.animationEnd, track.transition.end);
  return track;
}

export function displayFix(record: TrafficRecord, now: number) {
  const position = new Vector3(), heading = new Vector3();
  sampleTrafficMotion(updateTrafficMotion(undefined, record, now), now, position, heading);
  return vectorToLatLon(position);
}
