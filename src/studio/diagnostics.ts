export const targets = {
  local: { label: 'Bu bilgisayar · 127.0.0.1', address: '127.0.0.1' },
  astra: { label: 'Astra · test.curocx.com', address: 'test.curocx.com' },
} as const
export type ProbeTarget = keyof typeof targets
export type ProbeSample = { at: number; ms: number | null }
export type ProbeThresholds = { latency: number; jitter: number; loss: number }
export const sampleLimit = 300

export function readProbe(payload: unknown): number | null | undefined {
  if (!payload || typeof payload !== 'object' || !('ms' in payload)) return undefined
  const { ms } = payload
  return ms === null || (typeof ms === 'number' && Number.isFinite(ms) && ms >= 0) ? ms : undefined
}

export function addProbe(history: ProbeSample[], sample: ProbeSample) {
  return [...history.slice(1 - sampleLimit), sample]
}

export function probeStats(samples: ProbeSample[]) {
  const measured: number[] = []
  let delta = 0, pairs = 0, previous: number | null = null
  for (const { ms } of samples) {
    if (ms !== null) {
      measured.push(ms)
      if (previous !== null) {
        delta += Math.abs(ms - previous)
        pairs += 1
      }
    }
    previous = ms
  }
  measured.sort((a, b) => a - b)
  return {
    count: samples.length,
    dropped: samples.length - measured.length,
    latest: samples.at(-1)?.ms ?? null,
    mean: measured.length ? measured.reduce((total, ms) => total + ms, 0) / measured.length : null,
    p95: measured[Math.ceil(measured.length * 0.95) - 1] ?? null,
    jitter: pairs ? delta / pairs : null,
    loss: samples.length ? 100 * (samples.length - measured.length) / samples.length : null,
  }
}

export function probeAlerts(stats: ReturnType<typeof probeStats>, thresholds: ProbeThresholds) {
  return {
    latency: stats.latest !== null && stats.latest >= thresholds.latency,
    jitter: stats.jitter !== null && stats.jitter >= thresholds.jitter,
    loss: stats.loss !== null && stats.loss >= thresholds.loss,
  }
}

export function latencyCsv(target: ProbeTarget, samples: ProbeSample[]) {
  const header = 'Zaman UTC,Hedef,Gecikme (ms),Durum'
  return [header, ...samples.map(({ at, ms }) =>
    [new Date(at).toISOString(), targets[target].address, ms ?? '', ms === null ? 'Yanıt yok' : 'Yanıt alındı'].join(',')
  )].join('\r\n')
}

export type WifiRow = {
  ssid: string
  band: string
  channel: number
  channel_width_mhz: number
  rssi_dbm: number
  security: string
  connected: boolean
}

export type WifiScan = {
  backend: string
  unavailable: boolean
  hints: Record<string, number[]>
  rows: WifiRow[]
}

export const wifiBands = ['2.4 GHz', '5 GHz', '6 GHz'] as const
const isChannel = (value: unknown): value is number =>
  typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 233
const objectValue = (value: unknown): value is Record<string, unknown> =>
  !!value && typeof value === 'object' && !Array.isArray(value)

function isWifiRow(value: unknown): value is WifiRow {
  if (!objectValue(value)) return false
  return typeof value.ssid === 'string' && typeof value.band === 'string'
    && (value.channel === 0 || isChannel(value.channel))
    && typeof value.channel_width_mhz === 'number' && Number.isFinite(value.channel_width_mhz)
    && typeof value.rssi_dbm === 'number' && Number.isFinite(value.rssi_dbm)
    && typeof value.security === 'string' && typeof value.connected === 'boolean'
}

export function readWifiScan(value: unknown): WifiScan | undefined {
  if (!objectValue(value) || typeof value.backend !== 'string' || typeof value.unavailable !== 'boolean'
      || !Array.isArray(value.rows) || !value.rows.every(isWifiRow) || !objectValue(value.hints)) return undefined
  const hints: Record<string, number[]> = {}
  for (const band of wifiBands) {
    const channels = value.hints[band]
    if (Array.isArray(channels)) {
      const valid = [...new Set(channels.filter(isChannel))]
      if (valid.length) hints[band] = valid
    }
  }
  return { backend: value.backend, unavailable: value.unavailable, rows: value.rows, hints }
}

export function wifiOccupancy(rows: WifiRow[]) {
  return wifiBands.flatMap(band => {
    const channels = new Map<number, number>()
    for (const row of rows) {
      if (row.band === band && isChannel(row.channel)) channels.set(row.channel, (channels.get(row.channel) ?? 0) + 1)
    }
    if (!channels.size) return []
    return [{ band, channels: [...channels].sort(([left], [right]) => left - right) }]
  })
}
