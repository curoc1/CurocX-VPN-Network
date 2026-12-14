export const globeVertex = /* glsl */ `
  varying vec3 vObjectPosition;
  varying vec3 vWorldNormal;
  varying vec3 vWorldPosition;
  varying vec3 vWorldEast;
  void main() {
    vObjectPosition = position;
    vWorldNormal = normalize(mat3(modelMatrix) * normal);
    vWorldEast = mat3(modelMatrix) * vec3(normal.z, 0.0, -normal.x);
    vec4 worldPosition = modelMatrix * vec4(position, 1.0);
    vWorldPosition = worldPosition.xyz;
    gl_Position = projectionMatrix * viewMatrix * worldPosition;
  }
`;

export const globeFragment = /* glsl */ `
  uniform sampler2D uLand;
  uniform sampler2D uSurface;
  uniform vec2 uLandTexel;
  varying vec3 vObjectPosition;
  varying vec3 vWorldNormal;
  varying vec3 vWorldPosition;
  varying vec3 vWorldEast;
  const float PI = 3.141592653589793;
  void main() {
    vec3 n = normalize(vObjectPosition);
    // Same -Z-east inverse as vectorToLatLon; texture u increases eastward.
    vec2 uv = vec2(atan(-n.z, n.x) / (2.0 * PI) + 0.5, asin(clamp(n.y, -1.0, 1.0)) / PI + 0.5);
    float land = texture2D(uLand, uv).r;
    vec3 material = texture2D(uSurface, uv).rgb;
    vec3 viewDirection = normalize(cameraPosition - vWorldPosition);
    vec3 normal = normalize(vWorldNormal);
    vec3 east = normalize(vWorldEast + vec3(0.00001));
    vec3 north = normalize(cross(normal, east));
    // Directional studio sunlight, shared with the atmosphere. The unlit
    // hemisphere keeps only a very small graphite fill; this is a real terminator.
    vec3 sun = normalize(vec3(0.20, 0.80, 0.58));
    float solarAngle = dot(normal, sun);
    float daylight = smoothstep(-0.045, 0.13, solarAngle);
    float facing = max(dot(normal, viewDirection), 0.0);
    vec2 relief = (material.rg * 2.0 - 1.0) * 0.66;
    // A shallow cartographic bevel makes the authoritative land silhouette read
    // as engraved metal, without displacing or changing country geometry.
    vec2 coastSlope = vec2(
      texture2D(uLand, uv - vec2(uLandTexel.x, 0.0)).r - texture2D(uLand, uv + vec2(uLandTexel.x, 0.0)).r,
      texture2D(uLand, uv - vec2(0.0, uLandTexel.y)).r - texture2D(uLand, uv + vec2(0.0, uLandTexel.y)).r
    );
    vec2 slope = relief * land + coastSlope * 0.22;
    vec3 terrainNormal = normalize(normal + east * slope.x + north * slope.y);
    vec3 halfVector = normalize(sun + viewDirection);
    float diffuse = max(dot(terrainNormal, sun), 0.0);
    float mineral = smoothstep(0.24, 0.79, material.b);
    vec3 graphite = mix(vec3(0.039, 0.050, 0.066), vec3(0.115, 0.134, 0.157), mineral);
    vec3 continents = graphite * (0.075 + diffuse * 1.14) * (0.22 + daylight * 0.78);
    // Broad mineral reflections on land; a tighter, smoother ocean reflection.
    float landSpecular = pow(max(dot(terrainNormal, halfVector), 0.0), 28.0);
    continents += vec3(0.20, 0.23, 0.27) * landSpecular * daylight * (0.18 + mineral * 0.55);
    float oceanSpecular = pow(max(dot(normal, halfVector), 0.0), 104.0);
    float oceanSheen = pow(max(dot(normal, halfVector), 0.0), 12.0);
    vec3 ocean = vec3(0.002, 0.0045, 0.009) * (0.25 + daylight * 0.75);
    ocean += vec3(0.29, 0.37, 0.46) * (oceanSpecular * 0.48 + oceanSheen * 0.028) * daylight;
    vec3 surface = mix(ocean, continents, land);
    // Hairline 10-degree longitude/latitude grid, subdued on the dark side.
    vec2 grid = abs(fract(vec2(uv.x * 36.0, uv.y * 18.0) + 0.5) - 0.5);
    vec2 lineWidth = fwidth(vec2(uv.x * 36.0, uv.y * 18.0));
    float gridLine = 1.0 - min(smoothstep(lineWidth.x * 0.2, lineWidth.x * 0.65, grid.x), smoothstep(lineWidth.y * 0.2, lineWidth.y * 0.65, grid.y));
    surface += vec3(0.045, 0.061, 0.08) * gridLine * (1.0 - land * 0.76) * facing * (0.08 + daylight * 0.25);
    float rim = pow(1.0 - facing, 6.0);
    float limbLight = smoothstep(-0.3, 0.75, solarAngle);
    surface += vec3(0.31, 0.43, 0.57) * rim * (0.035 + limbLight * 0.64);
    gl_FragColor = vec4(surface, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`;

export const atmosphereFragment = /* glsl */ `
  uniform float uOpacity;
  uniform float uPower;
  varying vec3 vWorldNormal;
  varying vec3 vWorldPosition;
  void main() {
    vec3 viewDirection = normalize(cameraPosition - vWorldPosition);
    float edge = 1.0 - abs(dot(normalize(vWorldNormal), viewDirection));
    float solarAngle = dot(normalize(vWorldNormal), normalize(vec3(0.20, 0.80, 0.58)));
    float light = smoothstep(-0.28, 0.72, solarAngle);
    float alpha = pow(max(edge, 0.0), uPower) * uOpacity * (0.055 + light * 0.945);
    gl_FragColor = vec4(mix(vec3(0.30, 0.47, 0.68), vec3(0.75, 0.85, 1.0), light), alpha);
  }
`;

export const selectionFragment = /* glsl */ `
  uniform sampler2D uMask;
  varying vec3 vObjectPosition;
  varying vec3 vWorldNormal;
  varying vec3 vWorldPosition;
  const float PI = 3.141592653589793;
  void main() {
    vec3 n = normalize(vObjectPosition);
    vec2 uv = vec2(atan(-n.z, n.x) / (2.0 * PI) + 0.5, asin(clamp(n.y, -1.0, 1.0)) / PI + 0.5);
    float mask = texture2D(uMask, uv).r;
    if (mask < 0.02) discard;
    float facing = max(dot(normalize(vWorldNormal), normalize(cameraPosition - vWorldPosition)), 0.0);
    float hatch = smoothstep(0.84, 0.97, fract((uv.x + uv.y) * 720.0));
    vec3 silver = mix(vec3(0.34, 0.49, 0.61), vec3(0.76, 0.90, 1.0), pow(facing, 3.0));
    gl_FragColor = vec4(silver, mask * (0.15 + facing * 0.20 + hatch * 0.035));
  }
`;
