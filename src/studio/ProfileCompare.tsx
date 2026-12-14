import { useId, useRef, useState } from 'react'
import { FileSearch } from 'lucide-react'
import { summarize } from './profileSummary'
import './ProfileCompare.css'

type Summary = ReturnType<typeof summarize>
type Slot = 'a' | 'b'
type FileRead = { summary?: Summary; error?: string; busy?: boolean }
type Comparison = { a: Summary; b: Summary }
type History = Comparison & { at: number; id: number }
const slots = ['a', 'b'] as const
const slotName = { a: 'Profil A', b: 'Profil B' }
const limit = 262_144
const historyLimit = 8
let historyInMemory: History[] = []
let historyId = 0

const fields = [
  ['peers', 'Eş sayısı'],
  ['routes', 'İzin verilen rota sayısı'],
  ['v4', 'IPv4 varsayılan rotası'],
  ['v6', 'IPv6 varsayılan rotası'],
  ['dns', 'DNS ayarı'],
  ['commands', 'Başlatma ve durdurma komutları'],
  ['privateKey', 'Özel anahtar alanı'],
  ['publicKeys', 'Eş açık anahtar alanı sayısı'],
] as const

export function profileDifferences(a: Summary, b: Summary) {
  return fields.map(([key, label]) => ({ key, label, a: a[key], b: b[key], changed: a[key] !== b[key] }))
}

export function profileWarnings(summary: Summary) {
  const warnings: string[] = []
  if (summary.commands) warnings.push('Profil başlatılırken veya durdurulurken çalışabilecek komut alanları içeriyor.')
  if (summary.v4 || summary.v6) {
    const families = summary.v4 && summary.v6 ? 'IPv4 ve IPv6' : summary.v4 ? 'IPv4' : 'IPv6'
    warnings.push(families + ' için varsayılan rota tanımlı. Profil etkinleşirse bu ailedeki tüm trafik tünele yönlenebilir.')
  }
  if (!summary.privateKey || !summary.peers || summary.publicKeys !== summary.peers) {
    warnings.push('Özel anahtar, eş veya açık anahtar alanlarında eksik ya da yinelenen satır olabilir.')
  }
  return warnings
}

function display(value: number | boolean) {
  return typeof value === 'boolean' ? value ? 'Var' : 'Yok' : value
}

export function ProfileCompare() {
  const title = useId()
  const [files, setFiles] = useState<Record<Slot, FileRead>>({ a: {}, b: {} })
  const [history, setHistory] = useState(historyInMemory)
  const [saved, setSaved] = useState(false)
  const reads = useRef({ a: 0, b: 0 })
  const a = files.a.summary, b = files.b.summary
  const comparison = a && b ? profileDifferences(a, b) : null
  const changes = comparison?.filter(item => item.changed).length ?? 0

  async function pick(slot: Slot, file: File) {
    const generation = ++reads.current[slot]
    setSaved(false)
    setFiles(previous => ({ ...previous, [slot]: { busy: true } }))
    let result: FileRead
    try {
      if (file.size > limit) throw Error()
      result = { summary: summarize(await file.text()) }
    } catch {
      result = { error: 'Dosya okunamadı. En fazla 256 KB boyutunda bir WireGuard .conf dosyası seç.' }
    }
    if (reads.current[slot] === generation) setFiles(previous => ({ ...previous, [slot]: result }))
  }

  function load(item: History) {
    reads.current = { a: reads.current.a + 1, b: reads.current.b + 1 }
    setFiles({ a: { summary: item.a }, b: { summary: item.b } })
    setSaved(true)
  }

  function save() {
    if (!a || !b || saved) return
    historyInMemory = [{ at: Date.now(), id: ++historyId, a, b }, ...historyInMemory].slice(0, historyLimit)
    setHistory(historyInMemory)
    setSaved(true)
  }

  function clearHistory() {
    historyInMemory = []
    setHistory(historyInMemory)
    setSaved(false)
  }

  return <section className="workCard profileCompare" aria-labelledby={title}>
    <h2 id={title}><FileSearch size={20} aria-hidden="true" /> Profilleri karşılaştır</h2>
    <p>İki WireGuard profili seç. Dosyalar bu cihazda okunur. Görünüm ve geçmiş yalnızca alan sayılarını ve ayarların varlığını içerir.</p>
    <div className="profileCompare-pickers">
      {slots.map(slot => <div key={slot}>
        <label>{slotName[slot]} · WireGuard .conf
          <input type="file" accept=".conf" onChange={event => {
            const file = event.currentTarget.files?.[0]
            event.currentTarget.value = ''
            if (file) void pick(slot, file)
          }} />
        </label>
        <p role={files[slot].error ? 'alert' : 'status'}>{files[slot].error ?? (files[slot].busy
          ? 'Dosya okunuyor…' : files[slot].summary ? 'Özet hazır' : 'Dosya bekleniyor')}</p>
      </div>)}
    </div>
    {comparison && <div>
      <h3>{changes ? changes + ' alanda fark var' : 'Özet alanları eşleşiyor'}</h3>
      <table className="profileCompare-table">
        <thead><tr><th scope="col">Alan</th><th scope="col">Profil A</th><th scope="col">Profil B</th></tr></thead>
        <tbody>{comparison.map(row => <tr key={row.key} data-changed={row.changed}>
          <th scope="row">{row.label}{row.changed && <small>Farklı</small>}</th><td>{display(row.a)}</td><td>{display(row.b)}</td>
        </tr>)}</tbody>
      </table>
      {slots.map(slot => {
        const summary = files[slot].summary
        const warnings = summary ? profileWarnings(summary) : []
        return warnings.length > 0 && <div className="profileCompare-warning" key={slot}>
          <strong>{slotName[slot]} için dikkat edilecekler</strong><ul>{warnings.map(message => <li key={message}>{message}</li>)}</ul>
        </div>
      })}
      <button type="button" className="profileCompare-action" disabled={saved} onClick={save}>
        {saved ? 'Özet geçmişte' : 'Özeti geçmişe ekle'}
      </button>
    </div>}
    <details className="profileCompare-history">
      <summary>Karşılaştırma geçmişi · {history.length}</summary>
      {history.length ? <>
        <ul>{history.map(item => <li key={item.id}>
          <button type="button" onClick={() => load(item)}>
            <time dateTime={new Date(item.at).toISOString()}>{new Date(item.at).toLocaleString('tr-TR')}</time>
            <span>{profileDifferences(item.a, item.b).filter(row => row.changed).length} fark · Aç</span>
          </button>
        </li>)}</ul>
        <button type="button" onClick={clearHistory}>Geçmişi temizle</button>
      </> : <p>Bu oturumda kaydedilen karşılaştırma yok.</p>}
    </details>
  </section>
}
