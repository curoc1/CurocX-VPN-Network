import { useMemo, useRef, useState } from 'react'
import { Activity, ChevronLeft, ChevronRight, FileUp, Network, X } from 'lucide-react'
import { captureLimit, parseCapture, type Capture, type Packet } from './captureFile'
import PacketInspector from './PacketInspector'
import './PacketView.css'

const digits = new Intl.NumberFormat('tr-TR')
const seconds = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 3 })
const timeFormat = new Intl.DateTimeFormat('tr-TR', {
  dateStyle: 'medium', timeStyle: 'medium',
})
const pageSize = 60
const graphBins = 54
const linkLabels: Record<number, string> = {
  0: 'Loopback', 1: 'Ethernet', 12: 'Ham IP', 101: 'Ham IP', 108: 'Loopback',
  113: 'Linux SLL', 228: 'Ham IPv4', 229: 'Ham IPv6', 276: 'Linux SLL2',
}

function duration(value: number) {
  return seconds.format(value) + ' sn'
}

function endpoint(address: string, port?: number) {
  if (address === '—' || port === undefined) return address
  return (address.includes(':') ? '[' + address + ']' : address) + ':' + port
}

function countBytes(value: number) {
  return value >= 1e6 ? seconds.format(value / 1e6) + ' MB'
    : value >= 1e3 ? seconds.format(value / 1e3) + ' kB' : digits.format(value) + ' B'
}

function summarize(rows: Packet[]) {
  let first = Infinity, last = -Infinity, total = 0
  const protocols = new Map<string, number>()
  const networks = new Set<string>()
  for (const row of rows) {
    total += row.size
    protocols.set(row.protocol, (protocols.get(row.protocol) ?? 0) + 1)
    if (row.network !== '—') networks.add(row.network)
    if (row.time === null) continue
    first = Math.min(row.time, first)
    last = Math.max(row.time, last)
  }
  return { first, last, total, networks, protocols: [...protocols].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])) }
}

export default function PacketView() {
  const request = useRef(0)
  const [capture, setCapture] = useState<(Capture & { id: number }) | null>(null)
  const [fileName, setFileName] = useState('')
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)
  const [protocol, setProtocol] = useState('')
  const [address, setAddress] = useState('')
  const [port, setPort] = useState('')
  const [page, setPage] = useState(0)
  const [selected, setSelected] = useState<number | null>(null)
  const summary = useMemo(() => summarize(capture?.packets ?? []), [capture])
  const filtered = useMemo(() => {
    const term = address.trim().toLowerCase()
    return (capture?.packets ?? []).filter(packet =>
      (!protocol || packet.protocol === protocol || packet.network === protocol)
      && (!term || packet.source.toLowerCase().includes(term) || packet.destination.toLowerCase().includes(term))
      && (!port || packet.sourcePort === Number(port) || packet.destinationPort === Number(port)),
    )
  }, [capture, protocol, address, port])
  const focus = (selected === null ? undefined : filtered.find(packet => packet.index === selected)) ?? filtered[page * pageSize]
  const inspection = useMemo(() => focus ? capture?.inspect(focus.index) : null, [capture, focus])
  const timed = Number.isFinite(summary.first)
  const range = timed ? Math.max(summary.last - summary.first, .001) : 0
  const bins = useMemo(() => {
    const counts = Array<number>(graphBins).fill(0)
    if (range) for (const p of filtered) {
      if (p.time !== null) counts[Math.min(graphBins - 1, Math.max(0, Math.floor((p.time - summary.first) / range * graphBins)))]++
    }
    return counts
  }, [filtered, range, summary.first])
  const peak = Math.max(0, ...bins)

  async function open(file: File) {
    const current = ++request.current
    setMessage('')
    setCapture(null)
    setFileName(file.name)
    resetFilters()
    if (file.size > captureLimit) {
      setLoading(false)
      setMessage('Dosya 32 MiB sınırını aşıyor.')
      return
    }
    setLoading(true)
    try {
      const bytes = await file.arrayBuffer()
      if (current === request.current) setCapture({ ...parseCapture(bytes), id: current })
    } catch (error) {
      if (current === request.current) setMessage(error instanceof Error ? error.message : 'Dosya okunamadı.')
    } finally {
      if (current === request.current) setLoading(false)
    }
  }

  function resetFilters() {
    setProtocol('')
    setAddress('')
    setPort('')
    setPage(0)
    setSelected(null)
  }

  return (
    <section className="packet-view" aria-label="Paket inceleme">
      <div className="packet-view-head">
        <div>
          <div className="packet-view-title"><Network size={20} /><h2>Paket inceleme</h2></div>
          <p>PCAP ve PCAPNG dosyalarındaki ağ başlıklarını cihazında incele.</p>
        </div>
        <label className="packet-view-open">
          <FileUp size={17} /> Dosya seç
          <input type="file" accept=".pcap,.pcapng,application/vnd.tcpdump.pcap" onChange={event => {
            const file = event.target.files?.[0]
            if (file) void open(file)
            event.target.value = ''
          }} />
        </label>
      </div>
      {(loading || message) && <p className="packet-view-notice" role={message ? 'alert' : 'status'}>{message || 'Dosya okunuyor…'}</p>}
      {!capture && !message && !loading && <div className="packet-view-empty">
        <Activity size={26} />
        <p>Bir kayıt dosyası seçtiğinde protokoller, zaman çizelgesi ve paketler burada görünür.</p>
        <small>En fazla 32 MiB</small>
      </div>}

      {capture && <>
        <div className="packet-view-meta">
          <strong title={fileName}>{fileName}</strong>
          <span>{capture.format}</span>
          <span>{digits.format(capture.packets.length)} paket</span>
          <span>{countBytes(summary.total)}</span>
          {capture.limited && <span>İlk 50.000 paket</span>}
          <button type="button" className="packet-view-close" onClick={() => {
            request.current++
            setCapture(null)
            setFileName('')
            resetFilters()
          }}><X size={14} /> Kaydı kapat</button>
        </div>
        <div className="packet-view-summary">
          <div className="packet-view-card">
            <h3>Protokoller</h3>
            <div className="packet-view-protocols">
              {summary.protocols.map(([name, count]) => <button key={name} type="button" aria-pressed={protocol === name}
                onClick={() => { setProtocol(protocol === name ? '' : name); setPage(0); setSelected(null) }}>
                {name} <strong>{digits.format(count)}</strong>
              </button>)}
              {!summary.protocols.length && <span>Paket yok</span>}
            </div>
          </div>
          <div className="packet-view-card">
            <h3>Paketlerin zaman dağılımı</h3>
            {timed ? <>
              <div className="packet-view-graph" role="img" aria-label={'Zaman çizelgesi, en yüksek aralıkta ' + digits.format(peak) + ' paket'}>
                {bins.map((count, i) => <div key={i} style={{ height: count ? Math.max(3, count / peak * 100) + '%' : undefined }}
                  title={duration(i / graphBins * range) + ' · ' + digits.format(count) + ' paket'} />)}
              </div>
              <div className="packet-view-time"><span>0 sn</span><span>{duration((summary.last - summary.first) / 2)}</span><span>{duration(summary.last - summary.first)}</span></div>
            </> : <p>Zaman damgası bulunan paket yok.</p>}
          </div>
        </div>

        <div className="packet-view-filters">
          <label>Protokol<select value={protocol} onChange={event => { setProtocol(event.target.value); setPage(0); setSelected(null) }}>
            <option value="">Tümü</option>
            {[...new Set([...summary.protocols.map(([name]) => name), ...summary.networks])]
              .map(name => <option key={name}>{name}</option>)}
          </select></label>
          <label>IP adresi<input value={address} maxLength={70} onChange={event => { setAddress(event.target.value); setPage(0); setSelected(null) }} placeholder="Kaynak veya hedef" /></label>
          <label>Port<input type="number" min={0} max={65535} value={port} onChange={event => { setPort(event.target.value); setPage(0); setSelected(null) }} placeholder="Örn. 443" /></label>
          <button type="button" disabled={!protocol && !address && !port} onClick={resetFilters}><X size={15} /> Temizle</button>
        </div>

        <div className="packet-view-results">
          <div className="packet-view-card">
            <div className="packet-view-result-head"><h3>Paketler</h3><span>{digits.format(filtered.length)} sonuç</span></div>
            <div className="packet-view-table-scroll">
              <table className="packet-view-table">
                <thead><tr><th>No</th><th>Zaman</th><th>Kaynak</th><th>Hedef</th><th>Protokol</th><th>Boyut</th></tr></thead>
                <tbody>{filtered.slice(page * pageSize, (page + 1) * pageSize).map(packet => <tr key={packet.index} data-selected={focus?.index === packet.index} onClick={() => setSelected(packet.index)}>
                  <td><button type="button" aria-label={'Paket ' + packet.index} aria-pressed={focus?.index === packet.index} onClick={() => setSelected(packet.index)}>{packet.index}</button></td>
                  <td>{packet.time === null ? '—' : duration(packet.time - summary.first)}</td>
                  <td title={endpoint(packet.source, packet.sourcePort)}>{endpoint(packet.source, packet.sourcePort)}</td>
                  <td title={endpoint(packet.destination, packet.destinationPort)}>{endpoint(packet.destination, packet.destinationPort)}</td>
                  <td>{packet.protocol}</td>
                  <td>{digits.format(packet.size)} B</td>
                </tr>)}</tbody>
              </table>
              {!filtered.length && <p>Filtreye uyan paket yok.</p>}
            </div>
            {filtered.length > pageSize && <div className="packet-view-pages">
              <button type="button" aria-label="Önceki sayfa" disabled={page === 0} onClick={() => { setPage(page - 1); setSelected(null) }}><ChevronLeft size={17} /></button>
              <span>{page + 1} / {Math.ceil(filtered.length / pageSize)}</span>
              <button type="button" aria-label="Sonraki sayfa" disabled={(page + 1) * pageSize >= filtered.length} onClick={() => { setPage(page + 1); setSelected(null) }}><ChevronRight size={17} /></button>
            </div>}
          </div>
          <div className="packet-view-card packet-view-detail">
            <h3>Paket ayrıntısı{focus ? ' · ' + focus.index : ''}</h3>
            {focus ? <dl>
              <dt>Kayıt zamanı</dt><dd>{focus.time === null || Math.abs(focus.time) > 8.64e12 ? '—' : timeFormat.format(focus.time * 1000)}</dd>
              <dt>Bağlantı katmanı</dt><dd>{linkLabels[focus.link] ?? 'Tür ' + focus.link}</dd>
              <dt>Ağ katmanı</dt><dd>{focus.network}</dd>
              <dt>Protokol</dt><dd>{focus.protocol}</dd>
              <dt>Kaynak</dt><dd>{endpoint(focus.source, focus.sourcePort)}</dd>
              <dt>Hedef</dt><dd>{endpoint(focus.destination, focus.destinationPort)}</dd>
              <dt>Çerçeve boyutu / kaydedilen</dt><dd>{digits.format(focus.size)} B / {digits.format(focus.captured)} B</dd>
            </dl> : <p>İncelenecek paket yok.</p>}
          </div>
        </div>
        {inspection && focus && <PacketInspector key={capture.id + ':' + focus.index} inspection={inspection} />}
      </>}
    </section>
  )
}
