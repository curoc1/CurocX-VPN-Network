export type SceneMode = 'home' | 'earth' | 'network' | 'satellite' | 'traffic' | 'solar' | 'planet' | 'moon';
export type Overlay = 'systems' | 'projects' | 'about' | 'contact' | 'sources' | null;
export type CameraAction = { type: 'zoomIn' | 'zoomOut' | 'reset'; nonce: number };
