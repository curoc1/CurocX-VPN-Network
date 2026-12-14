import { useEffect, useMemo, useRef } from 'react';
import type { ThreeEvent } from '@react-three/fiber';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import {
  EARTH_RADIUS,
  countryPolygons,
  findCountryAt,
  getBorderLines,
  getCoastLines,
  getCountry,
  getCountryFeatures,
  latLonToVector,
  vectorToLatLon,
} from '../data/geography';
import type { Country, CountryFeature } from '../data/geography';
import {
  atmosphereFragment,
  globeFragment,
  globeVertex,
  selectionFragment,
} from './primitives/earthShaders';
import { makeLandTexture, makeSelectionTexture, makeSurfaceTexture } from './primitives/earthTextures';
import { GeographicLines, linePositions } from './primitives/GeographicLines';
import type { SceneMode } from '../app/types';

export interface EarthProps {
  selectedCountry: string | null;
  onCountrySelect: (id: string) => void;
  mode: SceneMode;
  quality: 'low' | 'high';
  reducedMotion?: boolean;
}

// Global cached geometry lines to avoid recalculating heavy 50m topology on re-renders
let cachedBorderPositions: Float32Array | null = null;
let cachedCoastPositions: Float32Array | null = null;

function getCachedBorders(): Float32Array {
  if (!cachedBorderPositions) {
    try {
      const borders = getBorderLines();
      cachedBorderPositions = linePositions(borders as unknown as number[][][], EARTH_RADIUS + 0.003);
    } catch {
      cachedBorderPositions = new Float32Array(0);
    }
  }
  return cachedBorderPositions;
}

function getCachedCoasts(): Float32Array {
  if (!cachedCoastPositions) {
    try {
      const coasts = getCoastLines();
      cachedCoastPositions = linePositions(coasts as unknown as number[][][], EARTH_RADIUS + 0.004);
    } catch {
      cachedCoastPositions = new Float32Array(0);
    }
  }
  return cachedCoastPositions;
}

/** Selected country animated reticle marker */
function CountryReticle({ country, reducedMotion }: { country: Country; reducedMotion: boolean }) {
  const position = useMemo(
    () => latLonToVector(country.lat, country.lon, EARTH_RADIUS + 0.015),
    [country.lat, country.lon],
  );
  const normal = useMemo(() => position.clone().normalize(), [position]);
  const quaternion = useMemo(
    () => new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), normal),
    [normal],
  );
  const ringRef = useRef<THREE.Mesh>(null);

  useFrame(({ clock }) => {
    if (ringRef.current) {
      const scale = reducedMotion ? 1 : 1 + Math.sin(clock.elapsedTime * 2.2) * 0.10;
      ringRef.current.scale.set(scale, scale, 1);
    }
  });

  return (
    <group position={position} quaternion={quaternion}>
      {/* Outer pulsing ring */}
      <mesh ref={ringRef}>
        <ringGeometry args={[0.027, 0.031, 48]} />
        <meshBasicMaterial color="#dbf3ff" side={THREE.DoubleSide} transparent opacity={0.95} depthWrite={false} />
      </mesh>
      {/* Inner solid target point */}
      <mesh>
        <circleGeometry args={[0.008, 24]} />
        <meshBasicMaterial color="#ffffff" side={THREE.DoubleSide} depthWrite={false} />
      </mesh>
      {/* Subtle crosshair ticks */}
      {[-0.042, 0.024].map((offset, i) => (
        <mesh key={`v-${i}`} position={[0, offset + 0.009, 0]}>
          <planeGeometry args={[0.0018, 0.014]} />
          <meshBasicMaterial color="#d2e7f3" side={THREE.DoubleSide} transparent opacity={0.7} depthWrite={false} />
        </mesh>
      ))}
      {[-0.042, 0.024].map((offset, i) => (
        <mesh key={`h-${i}`} position={[offset + 0.009, 0, 0]}>
          <planeGeometry args={[0.014, 0.0018]} />
          <meshBasicMaterial color="#d2e7f3" side={THREE.DoubleSide} transparent opacity={0.7} depthWrite={false} />
        </mesh>
      ))}
    </group>
  );
}

export function Earth({ selectedCountry, onCountrySelect, quality, reducedMotion = false }: EarthProps) {
  const pointerDownPos = useRef({ x: 0, y: 0 });

  // Resolution-dependent land mask canvas texture
  const landTexture = useMemo(
    () => makeLandTexture(quality === 'high' ? 2048 : 1024),
    [quality],
  );
  useEffect(() => () => { landTexture.dispose(); }, [landTexture]);

  const surfaceTexture = useMemo(() => makeSurfaceTexture(quality === 'high' ? 1024 : 512), [quality]);
  useEffect(() => () => { surfaceTexture.dispose(); }, [surfaceTexture]);

  // Globe shader material uniforms
  const globeUniforms = useMemo(
    () => ({
      uLand: { value: landTexture },
      uSurface: { value: surfaceTexture },
      uLandTexel: { value: new THREE.Vector2(1 / landTexture.image.width, 1 / landTexture.image.height) },
    }),
    [landTexture, surfaceTexture],
  );

  // Outer atmosphere glow uniforms
  const atmosphereUniforms = useMemo(
    () => ({
      uOpacity: { value: 0.52 },
      uPower: { value: 5.6 },
    }),
    [quality],
  );
  const outerAtmosphereUniforms = useMemo(() => ({
    uOpacity: { value: 0.12 },
    uPower: { value: 7.0 },
  }), []);

  // Borders and coastlines
  const borderPositions = useMemo(() => getCachedBorders(), []);
  const coastPositions = useMemo(() => getCachedCoasts(), []);

  // Selected country feature and dynamic mask texture
  const selectedFeature = useMemo<CountryFeature | null>(() => {
    if (!selectedCountry) return null;
    const features = getCountryFeatures();
    return features.find(f => String(f.id) === selectedCountry) ?? null;
  }, [selectedCountry]);

  const selectionTexture = useMemo(() => {
    if (!selectedFeature) return null;
    return makeSelectionTexture(selectedFeature);
  }, [selectedFeature]);

  useEffect(() => {
    return () => {
      selectionTexture?.dispose();
    };
  }, [selectionTexture]);

  const selectionUniforms = useMemo(
    () => ({ uMask: { value: selectionTexture } }),
    [selectionTexture],
  );

  // Highlight lines for the specific selected country
  const selectedBorderLines = useMemo(() => {
    if (!selectedFeature) return null;
    try {
      const polys = countryPolygons(selectedFeature);
      const lines: number[][][] = [];
      for (const poly of polys) {
        for (const ring of poly) {
          lines.push(ring as unknown as number[][]);
        }
      }
      return linePositions(lines, EARTH_RADIUS + 0.006);
    } catch {
      return null;
    }
  }, [selectedFeature]);

  const countryData = useMemo(() => {
    return selectedCountry ? getCountry(selectedCountry) : undefined;
  }, [selectedCountry]);

  // Pointer event handlers: discern distinct clicks from orbit rotations
  const handlePointerDown = (event: ThreeEvent<PointerEvent>) => {
    pointerDownPos.current = { x: event.nativeEvent.clientX, y: event.nativeEvent.clientY };
  };

  const handleClick = (event: ThreeEvent<MouseEvent>) => {
    event.stopPropagation();
    const dx = event.nativeEvent.clientX - pointerDownPos.current.x;
    const dy = event.nativeEvent.clientY - pointerDownPos.current.y;
    // Suppress if the user was actively panning or orbiting the sphere
    if (Math.hypot(dx, dy) > 6) return;
    if (!event.point) return;

    const { lat, lon } = vectorToLatLon(event.point);
    const hit = findCountryAt(lat, lon);
    if (hit) {
      onCountrySelect(hit.id);
    }
  };

  const sphereSegments = quality === 'high' ? 128 : 64;

  return (
    <group name="earth-system">
      {/* Base Earth Sphere with land mask and atmospheric shaders */}
      <mesh
        onPointerDown={handlePointerDown}
        onClick={handleClick}
        onPointerOver={() => { document.body.style.cursor = 'pointer'; }}
        onPointerOut={() => { document.body.style.cursor = ''; }}
      >
        <sphereGeometry args={[EARTH_RADIUS, sphereSegments, sphereSegments / 2]} />
        <shaderMaterial
          vertexShader={globeVertex}
          fragmentShader={globeFragment}
          uniforms={globeUniforms}
        />
      </mesh>

      {/* Outer Atmospheric Limb Glow */}
      <mesh scale={1.013} raycast={() => undefined}>
        <sphereGeometry args={[EARTH_RADIUS, sphereSegments, sphereSegments / 2]} />
        <shaderMaterial
          vertexShader={globeVertex}
          fragmentShader={atmosphereFragment}
          uniforms={atmosphereUniforms}
          transparent
          depthWrite={false}
          side={THREE.BackSide}
          blending={THREE.AdditiveBlending}
        />
      </mesh>

      {quality === 'high' && <mesh scale={1.035} raycast={() => undefined}>
        <sphereGeometry args={[EARTH_RADIUS, 96, 48]} />
        <shaderMaterial
          vertexShader={globeVertex}
          fragmentShader={atmosphereFragment}
          uniforms={outerAtmosphereUniforms}
          transparent
          depthWrite={false}
          side={THREE.BackSide}
          blending={THREE.AdditiveBlending}
        />
      </mesh>}

      {/* General Country Borders */}
      {borderPositions.length > 0 && (
        <GeographicLines
          positions={borderPositions}
          color="#b4c0ce"
          opacity={quality === 'high' ? 0.49 : 0.42}
          width={0.58}
        />
      )}

      {/* Coastline Definition */}
      {coastPositions.length > 0 && (
        <GeographicLines
          positions={coastPositions}
          color="#e2edf7"
          opacity={quality === 'high' ? 0.85 : 0.73}
          width={0.94}
        />
      )}

      {/* Selected Country Shaded Emphasis Mask */}
      {selectionTexture && (
        <mesh scale={1.0015} raycast={() => undefined}>
          <sphereGeometry args={[EARTH_RADIUS, sphereSegments, sphereSegments / 2]} />
          <shaderMaterial
            vertexShader={globeVertex}
            fragmentShader={selectionFragment}
            uniforms={selectionUniforms}
            transparent
            depthWrite={false}
            side={THREE.FrontSide}
          />
        </mesh>
      )}

      {/* Selected Country Glowing Highlight Borders */}
      {selectedBorderLines && selectedBorderLines.length > 0 && (
        <>
          <GeographicLines positions={selectedBorderLines} color="#88bde5" opacity={0.15} width={5.5} />
          <GeographicLines positions={selectedBorderLines} color="#ecf8ff" opacity={0.98} width={1.55} />
        </>
      )}

      {/* Selected Country Coordinate Reticle */}
      {countryData && <CountryReticle country={countryData} reducedMotion={reducedMotion} />}
    </group>
  );
}

export default Earth;
