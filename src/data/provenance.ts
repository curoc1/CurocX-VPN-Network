export const DATA_STATUSES = ['live', 'cached', 'delayed', 'estimated', 'authoritative_static', 'unavailable', 'demo_only'] as const;
export type DataStatus = (typeof DATA_STATUSES)[number];

export interface Provenance {
  status: DataStatus;
  source: string;
  url: string;
  retrievedAt?: string;
  epoch?: string;
  note?: string;
}

export interface DataResult<T> {
  data: T | null;
  provenance: Provenance;
}

export const STATUS_LABELS: Record<DataStatus, string> = {
  live: 'Canlı ölçüm',
  cached: 'Önbellek',
  delayed: 'Gecikmeli',
  estimated: 'Hesaplanan',
  authoritative_static: 'Doğrulanmış sabit veri',
  unavailable: 'Veri kullanılamıyor',
  demo_only: 'Yalnızca demo',
};

export function isProvenance(value: unknown): value is Provenance {
  if (!value || typeof value !== 'object') return false;
  const p = value as Record<string, unknown>;
  if (!DATA_STATUSES.includes(p.status as DataStatus) || typeof p.source !== 'string' || !p.source.trim() || typeof p.url !== 'string') return false;
  try { if (!['https:', 'http:'].includes(new URL(p.url).protocol)) return false; } catch { return false; }
  return ['retrievedAt', 'epoch'].every(key => p[key] === undefined || (typeof p[key] === 'string' && Number.isFinite(Date.parse(p[key] as string))));
}

export function unavailable<T>(source: string, url: string, note: string): DataResult<T> {
  return { data: null, provenance: { status: 'unavailable', source, url, note } };
}

/** Require numeric input so null, empty strings and booleans never become coordinates. */
export function coordinate(value: unknown, axis: 'lat' | 'lon'): number | null {
  const limit = axis === 'lat' ? 90 : 180;
  return typeof value === 'number' && Number.isFinite(value) && Math.abs(value) <= limit ? value : null;
}

export function safeText(value: unknown, maxLength = 100): string | null {
  if (typeof value !== 'string') return null;
  const text = value.replace(/[\u0000-\u001f\u007f]/g, '').trim().slice(0, maxLength);
  return text || null;
}
