import { Activity, ArrowDownUp, ChevronDown, ChevronRight, CirclePlus, Search, X } from 'lucide-react'
import { useId, useMemo, useRef, useState } from 'react'
import './Mercek.css'

type SortOrder = 'connections' | 'name'
type MercekProps = {
  initial?: string
  apps: [string, number][] | null
  onSockets: (name:string)=>void
  onRule: (name: string) => void
}

const numberFormat = new Intl.NumberFormat('tr-TR')
const percentageFormat = new Intl.NumberFormat('tr-TR', { style: 'percent', maximumFractionDigits: 1 })
const nameOrder = new Intl.Collator('tr-TR', { numeric: true, sensitivity: 'base' })

function searchKey(value: string) {
  return value.trim().toLocaleLowerCase('tr-TR').normalize('NFD').replace(/\p{M}/gu, '').replace(/ı/g, 'i')
}

export default function Mercek({ apps, onRule, onSockets, initial }: MercekProps) {
  const id = useId()
  const searchInput = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState('')
  const [sortOrder, setSortOrder] = useState<SortOrder>('connections')
  const [selectedName, setSelectedName] = useState<string|undefined>(initial)
  const searchTerm = searchKey(query)

  const rows = useMemo(() => {
    return (apps ?? [])
      .filter(([name]) => !searchTerm || searchKey(name).includes(searchTerm))
      .sort(([leftName, leftCount], [rightName, rightCount]) => {
        const byName = nameOrder.compare(leftName, rightName)
        return sortOrder === 'name' ? byName : rightCount - leftCount || byName
      })
  }, [apps, searchTerm, sortOrder])

  const totalConnections = apps?.reduce((total, [, count]) => total + count, 0) ?? 0
  const selected = rows.find(([name]) => name === selectedName) ?? rows[0]
  const emptyLabel = apps === null
    ? 'İşlem verisi alınamadı.'
    : apps.length === 0
      ? 'Kurulu TCP bağlantısı bulunamadı.'
      : 'Aramaya uyan uygulama bulunamadı.'

  return (
    <section className="mercek" aria-labelledby={`${id}-heading`}>
      <header className="mercek-header">
        <div className="mercek-mark"><Activity size={21} aria-hidden="true" /></div>
        <div>
          <h2 id={`${id}-heading`}>Ağ Merceği</h2>
          <p>Uygulama bağlantıları</p>
        </div>
      </header>

      <dl className="mercek-totals">
        <div>
          <dt>Uygulama</dt>
          <dd>{apps === null ? '—' : numberFormat.format(apps.length)}</dd>
        </div>
        <div>
          <dt>Kurulu TCP</dt>
          <dd>{apps === null ? '—' : numberFormat.format(totalConnections)}</dd>
        </div>
      </dl>

      <div className="mercek-tools">
        <div className="mercek-search" role="search" aria-label="Uygulama ara">
          <Search size={16} aria-hidden="true" />
          <input
            ref={searchInput}
            aria-label="Uygulama adı ara"
            placeholder="Uygulama ara"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          {query && (
            <button
              type="button"
              className="mercek-clear"
              aria-label="Aramayı temizle"
              onClick={() => {
                setQuery('')
                searchInput.current?.focus()
              }}
            >
              <X size={15} aria-hidden="true" />
            </button>
          )}
        </div>
        <div className="mercek-sort">
          <ArrowDownUp size={13} aria-hidden="true" />
          <select
            aria-label="Uygulama sıralaması"
            value={sortOrder}
            onChange={(event) => setSortOrder(event.target.value === 'name' ? 'name' : 'connections')}
          >
            <option value="connections">TCP sayısı</option>
            <option value="name">Ada göre</option>
          </select>
          <ChevronDown size={13} aria-hidden="true" />
        </div>
      </div>

      <div className="mercek-table">
        <div className="mercek-table-header" aria-hidden="true">
          <span>Uygulama</span><span>TCP</span>
        </div>
        {rows.length ? (
          <ul className="mercek-rows" aria-label="Uygulamalar ve kurulu TCP bağlantı sayıları">
            {rows.map(([name, count]) => (
              <li key={name}>
                <button
                  type="button"
                  className="mercek-row"
                  aria-pressed={name === selected?.[0]}
                  aria-label={`${name}, ${numberFormat.format(count)} kurulu TCP bağlantısı`}
                  title={name}
                  onClick={() => setSelectedName(name)}
                >
                  <span className="mercek-dot" aria-hidden="true" />
                  <span className="mercek-name">{name}</span>
                  <span className="mercek-count">{numberFormat.format(count)}</span>
                  <ChevronRight size={13} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        ) : <p className="mercek-empty" role="status">{emptyLabel}</p>}
      </div>

      {selected && (
        <div className="mercek-details">
          <div className="mercek-detail-heading">
            <h3>Uygulama ayrıntısı</h3>
            <p>{selected[0]}</p>
          </div>
          <dl className="mercek-detail-stats">
            <div>
              <dt>Kurulu TCP bağlantısı</dt>
              <dd>{numberFormat.format(selected[1])}</dd>
            </div>
            <div>
              <dt>Bağlantılardaki payı</dt>
              <dd>{totalConnections > 0 ? percentageFormat.format(selected[1] / totalConnections) : '—'}</dd>
            </div>
          </dl>
          <button type="button" className="mercek-rule openSockets" onClick={()=>onSockets(selected[0])}>Canlı soketlere git</button>
          <button type="button" className="mercek-rule" onClick={() => onRule(selected[0])}>
            <CirclePlus size={16} aria-hidden="true" /> Kural taslağı aç
          </button>
        </div>
      )}
    </section>
  )
}

