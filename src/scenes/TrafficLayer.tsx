import { useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { BufferAttribute, DynamicDrawUsage, Sphere, Vector3 } from 'three';
import { EARTH_RADIUS, vectorToLatLon } from '../data/coordinates';
import { findCountryAt } from '../data/geography';
import type { TrafficRecord } from '../data/liveTraffic';
import { EARTH_MEAN_RADIUS_M, sampleTrafficMotion, updateTrafficMotion, type TrafficMotion } from '../lib/trafficMotion';

const earth = new Sphere(new Vector3(), EARTH_RADIUS);
const vertexShader = `
  attribute vec3 tangent;
  uniform float aspect, pixelRatio, aircraft;
  varying vec2 direction;
  varying float detail, directional;

  void main() {
    vec4 view = modelViewMatrix * vec4(position, 1.0);
    vec4 clip = projectionMatrix * view;
    vec4 delta = projectionMatrix * modelViewMatrix * vec4(tangent, 0.0);
    // Derivative of the perspective divide, expressed in screen rather than NDC aspect.
    vec2 projected = (delta.xy * clip.w - clip.xy * delta.w) * vec2(aspect, 1.0);
    float lengthSquared = dot(projected, projected);
    direction = lengthSquared > 0.0000001 ? projected * inversesqrt(lengthSquared) : vec2(0.0, 1.0);
    directional = step(0.0000001, lengthSquared);
    detail = 1.0 - smoothstep(0.42, 2.95, -view.z);
    float farSize = mix(5.5, 5.2, aircraft);
    float nearSize = mix(16.0, 17.0, aircraft);
    gl_Position = clip;
    gl_PointSize = mix(farSize, nearSize, detail) * pixelRatio;
  }
`;

const fragmentShader = `
  uniform vec3 color;
  uniform float aircraft;
  varying vec2 direction;
  varying float detail, directional;

  float plane(vec2 p) {
    float x = abs(p.x);
    float body = max(x - (0.12 + 0.04 * (1.0 - abs(p.y))), abs(p.y + 0.04) - 0.82);
    float wing = max(x - 0.79, abs(p.y + x * 0.36 - 0.05) - 0.105);
    float tail = max(x - 0.35, abs(p.y + 0.58 + x * 0.28) - 0.10);
    return min(body, min(wing, tail));
  }

  float ship(vec2 p) {
    float bow = 0.48 - 0.45 * smoothstep(0.13, 0.88, p.y);
    float stern = 0.46 - 0.11 * smoothstep(0.54, 0.77, -p.y);
    return max(abs(p.x) - min(bow, stern), max(p.y - 0.87, -p.y - 0.72));
  }

  float arrow(vec2 p) {
    float x = abs(p.x);
    float head = max(x * 1.45 + p.y - 0.83, -p.y - 0.05);
    float tail = max(x - 0.22, abs(p.y + 0.37) - 0.40);
    return min(head, tail);
  }

  void main() {
    vec2 point = (gl_PointCoord * 2.0 - 1.0) * vec2(1.0, -1.0);
    vec2 local = vec2(dot(point, vec2(direction.y, -direction.x)), dot(point, direction));
    float shape = length(point) - mix(0.49, 0.41, detail);
    float cabin = 0.0;
    if (directional > 0.5) {
      if (aircraft > 0.5) {
        shape = mix(arrow(local), plane(local), smoothstep(0.25, 0.63, detail));
      } else {
        shape = mix(max(abs(local.x) * 1.55 + local.y - 0.76, abs(local.x) * 0.7 - local.y - 0.61), ship(local), detail);
        cabin = (1.0 - smoothstep(0.15, 0.23, max(abs(local.x), abs(local.y + 0.17)))) * detail;
      }
    }
    float edge = mix(0.16, 0.075, detail);
    float alpha = 1.0 - smoothstep(-edge, edge, shape);
    if (alpha < 0.015) discard;
    gl_FragColor = vec4(mix(color, vec3(0.16, 0.22, 0.27), cabin * 0.75), alpha * 0.93);
  }
`;

function Observations({ records, air, onSelect }: {
  records: TrafficRecord[];
  air: boolean;
  onSelect?: (record: TrafficRecord) => void;
}) {
  const [positions, tangents] = useMemo(() => Array.from({ length: 2 }, () => (
    new BufferAttribute(new Float32Array(records.length * 3), 3).setUsage(DynamicDrawUsage)
  )), [records.length]);
  const uniforms = useMemo(() => ({
    color: { value: air ? new Vector3(.65, .92, 1) : new Vector3(1, .77, .44) },
    aircraft: { value: air ? 1 : 0 },
    aspect: { value: 1 },
    pixelRatio: { value: 1 },
  }), [air]);
  const frame = useRef({ records: [] as TrafficRecord[], tracks: new Map<string, TrafficMotion>(), last: -1, moving: false });
  const vectors = useMemo(() => ({ position: new Vector3(), heading: new Vector3(), hit: new Vector3() }), []);

  useFrame(({ clock, size, viewport }) => {
    uniforms.aspect.value = size.width / Math.max(1, size.height);
    uniforms.pixelRatio.value = viewport.dpr;
    const state = frame.current;
    const changed = state.records !== records;
    if (!changed && (!state.moving || clock.elapsedTime - state.last < 1 / 35)) return;
    state.last = clock.elapsedTime;
    const now = Date.now();
    if (changed) {
      const tracks = new Map<string, TrafficMotion>();
      for (const record of records) tracks.set(record.id, updateTrafficMotion(state.tracks.get(record.id), record, now));
      state.tracks = tracks;
      state.records = records;
    }
    state.moving = false;
    records.forEach((record, index) => {
      const track = state.tracks.get(record.id)!;
      if (track.animationEnd > now) state.moving = true;
      const altitude = sampleTrafficMotion(track, now, vectors.position, vectors.heading);
      const radius = EARTH_RADIUS * (1 + Math.max(0, altitude) * 1000 / EARTH_MEAN_RADIUS_M) + .006;
      vectors.position.multiplyScalar(radius).toArray(positions.array, index * 3);
      vectors.heading.toArray(tangents.array, index * 3);
    });
    positions.needsUpdate = true;
    tangents.needsUpdate = true;
  });

  if (!records.length) return null;
  return (
    <points onUpdate={obj => { obj.geometry.boundingSphere = null; }} frustumCulled={false}
      name={air ? 'aircraft-observations' : 'vessel-observations'}
      onClick={event => {
        if (!onSelect || event.delta >= 5 || event.index === undefined || !records[event.index]) return;
        if (event.camera.position.length() > 3.8) {
          const hit = event.ray.intersectSphere(earth, vectors.hit);
          if (hit) {
            const point = vectorToLatLon(hit);
            if (findCountryAt(point.lat, point.lon)) return;
          }
        }
        event.stopPropagation();
        onSelect(records[event.index]);
      }}>
      <bufferGeometry>
        <primitive attach="attributes-position" object={positions} />
        <primitive attach="attributes-tangent" object={tangents} />
      </bufferGeometry>
      <shaderMaterial transparent depthWrite={false} uniforms={uniforms} vertexShader={vertexShader} fragmentShader={fragmentShader} />
    </points>
  );
}

export default function TrafficLayer({ aircraft, vessels, onSelect }: {
  aircraft: TrafficRecord[];
  vessels: TrafficRecord[];
  onSelect?: (record: TrafficRecord) => void;
}) {
  return <group><Observations records={aircraft} onSelect={onSelect} air /><Observations records={vessels} onSelect={onSelect} air={false} /></group>;
}
