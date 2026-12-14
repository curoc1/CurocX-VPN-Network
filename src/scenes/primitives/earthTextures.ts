import { CanvasTexture, ClampToEdgeWrapping, LinearFilter, LinearMipmapLinearFilter, RepeatWrapping } from 'three';
import { countryPolygons, getCountryFeatures, unwrapRing } from '../../data/geography';
import type { CountryFeature } from '../../data/geography';

function drawFeature(context: CanvasRenderingContext2D, country: CountryFeature, width: number, height: number) {
  for (const polygon of countryPolygons(country)) {
    // Draw neighboring copies to keep antimeridian islands continuous.
    for (const offset of [-width, 0, width]) {
      context.beginPath();
      for (const ring of polygon) {
        const points = unwrapRing(ring);
        points.forEach(([lon, lat], index) => {
          const x = (lon + 180) / 360 * width + offset;
          const y = (90 - lat) / 180 * height;
          if (index === 0) context.moveTo(x, y); else context.lineTo(x, y);
        });
        context.closePath();
      }
      context.fill('evenodd');
    }
  }
}

/** A cartographic land mask from Natural Earth, never synthetic night-light observations. */
export function makeLandTexture(resolution = 2048): CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = resolution;
  canvas.height = resolution / 2;
  const context = canvas.getContext('2d')!;
  context.fillStyle = '#000000';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = '#ffffff';
  for (const country of getCountryFeatures()) drawFeature(context, country, canvas.width, canvas.height);
  const texture = new CanvasTexture(canvas);
  texture.wrapS = RepeatWrapping;
  texture.wrapT = ClampToEdgeWrapping;
  texture.minFilter = LinearMipmapLinearFilter;
  texture.magFilter = LinearFilter;
  texture.anisotropy = 4;
  return texture;
}

export function makeSelectionTexture(country: CountryFeature): CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = 2048;
  canvas.height = 1024;
  const context = canvas.getContext('2d')!;
  context.fillStyle = '#000000';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = '#ffffff';
  drawFeature(context, country, canvas.width, canvas.height);
  const texture = new CanvasTexture(canvas);
  texture.wrapS = RepeatWrapping;
  texture.minFilter = LinearFilter;
  texture.magFilter = LinearFilter;
  texture.generateMipmaps = false;
  return texture;
}

// The relief below is a deterministic material study, not elevation, population,
// or observed night-light data. Baking it once keeps the fragment shader small.
const surfaceCanvases = new Map<number, HTMLCanvasElement>();

function lattice(x: number, y: number, z: number): number {
  let value = Math.imul(x, 374761393) ^ Math.imul(y, 668265263) ^ Math.imul(z, 2147483647);
  value = Math.imul(value ^ (value >>> 13), 1274126177);
  return ((value ^ (value >>> 16)) >>> 0) / 4294967295;
}

function noise3(x: number, y: number, z: number): number {
  const ix = Math.floor(x), iy = Math.floor(y), iz = Math.floor(z);
  const fx = x - ix, fy = y - iy, fz = z - iz;
  const sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy), sz = fz * fz * (3 - 2 * fz);
  const mix = (a: number, b: number, t: number) => a + (b - a) * t;
  return mix(
    mix(mix(lattice(ix, iy, iz), lattice(ix + 1, iy, iz), sx), mix(lattice(ix, iy + 1, iz), lattice(ix + 1, iy + 1, iz), sx), sy),
    mix(mix(lattice(ix, iy, iz + 1), lattice(ix + 1, iy, iz + 1), sx), mix(lattice(ix, iy + 1, iz + 1), lattice(ix + 1, iy + 1, iz + 1), sx), sy),
    sz,
  );
}

/** Packed tangent slope (RG) and sculptural relief (B), with opaque alpha. */
export function makeSurfaceTexture(resolution = 1024): CanvasTexture {
  let canvas = surfaceCanvases.get(resolution);
  if (!canvas) {
    canvas = document.createElement('canvas');
    canvas.width = resolution;
    canvas.height = resolution / 2;
    const width = canvas.width, height = canvas.height;
    const heights = new Float32Array(width * height);
    const longitudes = Array.from({ length: width }, (_, x) => (x / width - 0.5) * Math.PI * 2);
    const cosLon = longitudes.map(Math.cos), sinLon = longitudes.map(Math.sin);
    for (let y = 0; y < height; y++) {
      const latitude = (0.5 - y / (height - 1)) * Math.PI;
      const latitudeCos = Math.cos(latitude), ny = Math.sin(latitude);
      for (let x = 0; x < width; x++) {
        const nx = latitudeCos * cosLon[x], nz = latitudeCos * sinLon[x];
        const broad = noise3(nx * 5.4 + 17, ny * 5.4 + 31, nz * 5.4 + 47);
        const fold = noise3(nx * 18 + broad * 3, ny * 18 + 23, nz * 18 + 5);
        const ridge = 1 - Math.abs(noise3(nx * 43 + fold * 2, ny * 43 + broad * 3, nz * 43) * 2 - 1);
        const detail = noise3(nx * 105 + 7, ny * 105 + 19, nz * 105 + 41);
        const fine = noise3(nx * 237 + 3, ny * 237 + 11, nz * 237 + 29);
        const index = y * width + x;
        heights[index] = broad * 0.3 + fold * 0.2 + ridge * ridge * 0.3 + detail * 0.15 + fine * 0.05;
      }
    }
    const context = canvas.getContext('2d')!;
    const pixels = context.createImageData(width, height);
    for (let y = 0; y < height; y++) {
      const latitudeScale = Math.max(0.18, Math.sin(y / (height - 1) * Math.PI));
      for (let x = 0; x < width; x++) {
        const index = y * width + x, pixel = index * 4;
        const left = heights[y * width + (x + width - 1) % width];
        const right = heights[y * width + (x + 1) % width];
        const above = heights[Math.max(0, y - 1) * width + x];
        const below = heights[Math.min(height - 1, y + 1) * width + x];
        const strength = resolution / 1024;
        pixels.data[pixel] = 128 + (left - right) * 270 * strength / latitudeScale;
        pixels.data[pixel + 1] = 128 + (below - above) * 270 * strength;
        pixels.data[pixel + 2] = heights[index] * 255;
        // Keep alpha opaque: browser canvas storage premultiplies translucent RGB.
        pixels.data[pixel + 3] = 255;
      }
    }
    context.putImageData(pixels, 0, 0);
    surfaceCanvases.set(resolution, canvas);
  }
  const texture = new CanvasTexture(canvas);
  texture.wrapS = RepeatWrapping;
  texture.wrapT = ClampToEdgeWrapping;
  texture.minFilter = LinearMipmapLinearFilter;
  texture.magFilter = LinearFilter;
  texture.anisotropy = 4;
  return texture;
}
