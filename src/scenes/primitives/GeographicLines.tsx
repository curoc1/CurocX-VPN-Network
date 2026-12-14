import { useEffect, useMemo } from 'react';
import { useThree } from '@react-three/fiber';
import { LineSegments2 } from 'three/addons/lines/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/addons/lines/LineSegmentsGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';
import { latLonToVector } from '../../data/geography';

export function linePositions(lines: number[][][], radius: number): Float32Array {
  const positions: number[] = [];
  for (const line of lines) {
    for (let i = 1; i < line.length; i++) {
      const a = latLonToVector(line[i - 1][1], line[i - 1][0], radius);
      const b = latLonToVector(line[i][1], line[i][0], radius);
      // Subdivide long segments along the sphere, preventing their chords from sinking into it.
      const steps = Math.max(1, Math.ceil(a.angleTo(b) / 0.018));
      let previous = a;
      for (let j = 1; j <= steps; j++) {
        const current = a.clone().lerp(b, j / steps).normalize().multiplyScalar(radius);
        positions.push(previous.x, previous.y, previous.z, current.x, current.y, current.z);
        previous = current;
      }
    }
  }
  return new Float32Array(positions);
}

export function GeographicLines({ positions, color = '#dce6ed', opacity = 0.7, width = 0.7 }: {
  positions: Float32Array; color?: string; opacity?: number; width?: number;
}) {
  const size = useThree(state => state.size);
  const line = useMemo(() => {
    const geometry = new LineSegmentsGeometry();
    geometry.setPositions(positions);
    const material = new LineMaterial({ color, linewidth: width, transparent: true, opacity, depthWrite: false, toneMapped: false });
    const object = new LineSegments2(geometry, material);
    object.raycast = () => undefined;
    return object;
  }, [positions, color, opacity, width]);
  useEffect(() => { line.material.resolution.set(size.width, size.height); }, [line, size]);
  useEffect(() => () => { line.geometry.dispose(); line.material.dispose(); }, [line]);
  return <primitive object={line} />;
}
