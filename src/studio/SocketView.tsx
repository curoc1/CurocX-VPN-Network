import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDownUp, Download, Pause, Play, Search } from 'lucide-react'
import './SocketView.css'

type Endpoint = { ip: string; port: number }
type SocketRow = {
  id: string; process: string; pid: number | null; protocol: 'TCP' | 'UDP'; family: 4 | 6;
  local: Endpoint; remote: Endpoint | null; state: string
}
type Change = 'new' | 'changed' | 'closed'
type Diff = { row: SocketRow; kind: Change; until: number }
type Sample = { at: number; rows: SocketRow[] | null; error?: string }
type SortKey = 'process' | 'pid' | 'protocol' | 'local' | 'remote' | 'state'
const differenceLabels = { new: 'Yeni', changed: 'Değişti', closed: 'Kapandı' }
const transportOptions = ['TCP IPv4', 'TCP IPv6', 'UDP IPv4', 'UDP IPv6']
const fields: [SortKey, string][] = [
  ['process', 'Uygulama'], ['pid', 'PID'], ['protocol', 'Protokol'],
  ['local', 'Yerel uç'], ['remote', 'Uzak uç'], ['state', 'Durum'],
]

function endpointText(endpoint: Endpoint | null) {
  if (!endpoint) return '—'
  return endpoint.ip.includes(':') ? `[${endpoint.ip}]:${endpoint.port}` : `${endpoint.ip}:${endpoint.port}`
}

function compareRows(a: SocketRow, b: SocketRow, order: SortKey) {
  if (order === 'pid') return (a.pid ?? -1) - (b.pid ?? -1)
  if (order === 'local' || order === 'remote') {
    const left = a[order], right = b[order]
    return (left?.ip ?? '').localeCompare(right?.ip ?? '', undefined, { numeric: true })
      || (left?.port ?? -1) - (right?.port ?? -1)
  }
  if (order === 'protocol') return a.protocol.localeCompare(b.protocol) || a.family - b.family
  return a[order].localeCompare(b[order], 'tr', { numeric: true, sensitivity: 'base' })
}

function exportCsv(rows: { row: SocketRow; kind?: Change }[]) {
  const escape = (value: string | number | null) => {
    const cell = String(value ?? '')
    return `"${(/^[\s]*[=+@-]/.test(cell) ? "'" + cell : cell).replaceAll('"', '""')}"`
  }
  const csv = [
    [...fields.map(([, title]) => title), 'Değişiklik'],
    ...rows.map(({ row, kind }) => [
      row.process, row.pid, `${row.protocol} IPv${row.family}`, endpointText(row.local),
      row.remote ? endpointText(row.remote) : '', row.state, kind ? differenceLabels[kind] : '',
    ]),
  ].map(cells => cells.map(escape).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `curocx-soketler-${new Date().toISOString().slice(0, 10)}.csv`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export default function SocketView({ initial }: { initial?: string }) {
  const [query, setQuery] = useState(initial ?? '')
  const [protocol, setProtocol] = useState('')
  const [state, setState] = useState('')
  const [change, setChange] = useState('')
  const [sort, setSort] = useState<{ key: SortKey; descending: boolean }>({ key: 'process', descending: false })
  const [paused, setPaused] = useState(false)
  const [sample, setSample] = useState<Sample>()
  const [error, setError] = useState('')
  const [diffs, setDiffs] = useState<Map<string, Diff>>(new Map())
  const previous = useRef<Map<string, SocketRow> | undefined>(undefined)
  useEffect(() => setQuery(initial ?? ''), [initial])

  useEffect(() => {
    if (paused) return
    const cancel = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try {
        if (document.hidden) return
        const response = await fetch('/api/sockets', { headers:{'X-Studio':'read'}, cache: 'no-store', signal: cancel.signal })
        if (!response.ok) throw Error()
        const payload: Sample = await response.json()
        if (cancel.signal.aborted) return
        if (!Array.isArray(payload.rows)) {
          setError(payload.error || 'Soket listesi okunamadı.')
          return
        }
        const old = previous.current
        const current = new Map(payload.rows.map(row => [row.id, row]))
        const now = Date.now()
        setDiffs(last => {
          const next = new Map([...last].filter(([, item]) => item.until > now))
          if (old) {
            for (const [id, row] of current) {
              const prior = old.get(id)
              if (!prior || prior.state !== row.state) next.set(id, { row, kind: prior ? 'changed' : 'new', until: now + 3800 })
            }
            for (const [id, row] of old) if (!current.has(id)) next.set(id, { row, kind: 'closed', until: now + 3800 })
          }
          return next
        })
        previous.current = current
        setSample(payload)
        setError('')
      } catch {
        if (!cancel.signal.aborted) setError('Yerel soket servisi yanıt vermedi.')
      } finally {
        if (!cancel.signal.aborted) timer = setTimeout(poll, 1800)
      }
    }
    void poll()
    return () => { cancel.abort(); clearTimeout(timer) }
  }, [paused])

  const present = sample?.rows ?? []
  const states = useMemo(() => [...new Set([...present, ...[...diffs.values()].map(item => item.row)].map(row => row.state).filter(Boolean))].sort(), [present, diffs])
  const rows = useMemo(() => {
    const items: { row: SocketRow; kind?: Change }[] = present.map(row => ({ row, kind: diffs.get(row.id)?.kind }))
    for (const { row, kind } of diffs.values()) if (kind === 'closed') items.push({ row, kind })
    const search = query.trim().toLowerCase()
    return items.filter(({ row, kind }) => (
      (!protocol || protocol === `${row.protocol} IPv${row.family}`)
      && (!state || row.state === state)
      && (!change || kind === change)
      && (!search || `${row.process} ${row.pid ?? ''} ${row.protocol} ${row.state} ${endpointText(row.local)} ${endpointText(row.remote)}`.toLowerCase().includes(search))
    )).sort((a, b) => (sort.descending ? -1 : 1) * compareRows(a.row, b.row, sort.key))
  }, [present, diffs, query, protocol, state, change, sort])

  return (
    <section className="nws-sockets" aria-label="Canlı soketler">
      <header className="nws-socket-head">
        <div><h2>Canlı soketler</h2><p>TCP ve UDP uçları · IPv4 ve IPv6</p></div>
        <div className="nws-socket-actions">
          <button type="button" onClick={() => setPaused(!paused)}>{paused ? <Play size={15} /> : <Pause size={15} />}{paused ? 'Sürdür' : 'Duraklat'}</button>
          <button type="button" disabled={!rows.length} onClick={() => exportCsv(rows)}><Download size={15} /> CSV</button>
        </div>
      </header>
      <div className="nws-socket-filters">
        <label><Search size={16} aria-hidden="true" /><input type="search" aria-label="Uygulama, PID, IP veya port ara" placeholder="Uygulama, PID, IP veya port" value={query} onChange={event => setQuery(event.target.value)} /></label>
        <select aria-label="Protokole göre filtrele" value={protocol} onChange={event => setProtocol(event.target.value)}><option value="">Tüm protokoller</option>{transportOptions.map(value => <option key={value}>{value}</option>)}</select>
        <select aria-label="TCP durumuna göre filtrele" value={state} onChange={event => setState(event.target.value)}>
          <option value="">Tüm durumlar</option>{[...new Set([...states, ...(state ? [state] : [])])].map(value => <option key={value}>{value}</option>)}
        </select>
        <select aria-label="Son değişikliklere göre filtrele" value={change} onChange={event => setChange(event.target.value)}>
          <option value="">Tüm değişiklikler</option>{Object.entries(differenceLabels).map(([key,label]) => <option value={key} key={key}>{label}</option>)}
        </select>
      </div>
      <div className="nws-socket-scroll">
        <table>
          <thead><tr>{fields.map(([key, title]) => (
            <th key={key} scope="col" aria-sort={sort.key === key ? (sort.descending ? 'descending' : 'ascending') : undefined}>
              <button type="button" onClick={() => setSort({ key, descending: sort.key === key && !sort.descending })}>
                {title}<ArrowDownUp size={12} aria-hidden="true" />
              </button>
            </th>
          ))}<th scope="col">Değişiklik</th></tr></thead>
          <tbody>{rows.map(({ row, kind }) => (
            <tr key={row.id} data-change={kind}>
              <td title={row.process}>{row.process}</td><td>{row.pid ?? '—'}</td><td>{row.protocol} IPv{row.family}</td>
              <td>{endpointText(row.local)}</td><td>{endpointText(row.remote)}</td><td>{row.state || '—'}</td>
              <td>{kind ? differenceLabels[kind] : '—'}</td>
            </tr>
          ))}</tbody>
        </table>
        {!rows.length && <p className="nws-socket-empty">{sample ? 'Filtreye uyan soket görünmüyor.' : error || 'Soketler okunuyor…'}</p>}
      </div>
      <footer>
        <span>{sample ? `${rows.length.toLocaleString('tr-TR')} görünür · ${present.length.toLocaleString('tr-TR')} mevcut soket` : 'Ölçüm bekleniyor'}</span>
        <span role={error ? 'status' : undefined}>{error && sample ? `Son başarılı ölçüm gösteriliyor · ${error}` : paused ? 'Duraklatıldı' : sample ? new Date(sample.at).toLocaleTimeString('tr-TR') : ''}</span>
      </footer>
    </section>
  )
}
