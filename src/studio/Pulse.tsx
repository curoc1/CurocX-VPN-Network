import {average,averageSeconds,curve} from './series'
import { Activity, ArrowDown, ArrowUp } from 'lucide-react'
import { useId, useMemo, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import './Pulse.css'

type Sample = { at: number; interfaces: { name: string; rates: number[] }[] }
type Point = { at: number; rates: [number, number] | null }
type PlotPoint = Point & { rates: [number, number] }

const ranges = [
  { label: '30 sn', seconds: 30 },
  { label: '1 dk', seconds: 60 },
  { label: '5 dk', seconds: 300 },
  { label: '15 dk', seconds: 900 },
]
const directions = [
  { name: 'Alınan', icon: ArrowDown, color: 'var(--pulse-in)' },
  { name: 'Gönderilen', icon: ArrowUp, color: 'var(--pulse-out)' },
] as const
const clock = new Intl.DateTimeFormat('tr-TR', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
const number = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 })
const baseline = 95

const yPosition = (rate: number, scale: number) => baseline - rate / scale * 89

function formatRate(bytes: number) {
  const bits = bytes * 8
  if (bits >= 1e9) return `${number.format(bits / 1e9)} Gbit/sn`
  if (bits >= 1e6) return `${number.format(bits / 1e6)} Mbit/sn`
  if (bits >= 1e3) return `${number.format(bits / 1e3)} kbit/sn`
  return `${number.format(bits)} bit/sn`
}

function chartScale(peak: number) {
  const step = 10 ** Math.floor(Math.log10(peak))
  return step * ([1, 2, 4, 10].find(factor => factor * step >= peak) ?? 10)
}

export default function Pulse({ samples, iface }: { samples: Sample[]; iface: string }) {
  const graphId = useId()
  const [seconds, setSeconds] = useState(60)
  const [cursor, setCursor] = useState<number | null>(null)
  const end = samples.at(-1)?.at ?? Date.now()
  const start = end - seconds * 1000
  const windowSize=averageSeconds(seconds)
  const raw = useMemo(() => samples.filter(sample => sample.at >= start-windowSize*1000).map(sample => {
    const rates = sample.interfaces.find(item => item.name === iface)?.rates
    const received = rates?.[0]
    const sent = rates?.[1]
    const valid = received !== undefined && sent !== undefined
      && Number.isFinite(received) && Number.isFinite(sent) && received >= 0 && sent >= 0
    return { at: sample.at, rates: valid ? [received, sent] : null } satisfies Point
  }), [samples, iface, start,windowSize])
  const points=useMemo(()=>{
    const [down,up]=[0,1].map(k=>average(raw.map(p=>({at:p.at,value:p.rates?.[k]??null})),windowSize))
    return raw.map((p,i):Point=>({at:p.at,rates:p.rates?[down[i]!,up[i]!]:null})).filter(p=>p.at>=start)
  },[raw,start,windowSize])
  const last = points.at(-1)
  const selectedIndex = cursor === null || cursor < start ? -1 : points.findIndex(point => point.at === cursor)
  const selected = points[selectedIndex]
  const current = selected ?? last
  const { paths, scale, singlePoints } = useMemo(() => {
    const scale = chartScale(points.reduce((peak, point) => Math.max(peak, ...(point.rates ?? [])), 125))
    const runs: PlotPoint[][] = []
    let run: PlotPoint[] = []
    for (const point of points) {
      const previous = run.at(-1)
      if (!point.rates || (previous && point.at - previous.at > 3500)) {
        if (run.length) runs.push(run)
        run = []
      }
      if (point.rates) run.push({ at: point.at, rates: point.rates })
    }
    if (run.length) runs.push(run)
    const position = (point: PlotPoint) => (point.at - start) / (end - start) * 1000
    const paths = directions.flatMap(({ color }, index) => runs.filter(segment => segment.length > 1).map(segment => {
      const first = segment[0]
      const final = segment[segment.length - 1]
      const line = curve(segment.map(point=>({x:position(point),y:yPosition(point.rates[index],scale)})))
      const area = `${line} L ${position(final)} ${baseline} L ${position(first)} ${baseline} Z`
      return { key: `${index}-${first.at}`, color, index, line, area }
    }))
    return { paths, scale, singlePoints: runs.filter(segment => segment.length === 1).map(([point]) => point) }
  }, [points, start, end])
  const hasData = Boolean(paths.length || singlePoints.length)
  const canNavigate = hasData && points.length > 1
  const currentRates = current?.rates
  const selectedRates = selected?.rates
  const exact=selected&&raw.find(p=>p.at===selected.at)?.rates
  const x = (at: number) => (at - start) / (end - start) * 100
  const y = (rate: number) => yPosition(rate, scale)
  const emptyLabel = iface ? 'Bu ağ kartı için ölçüm bekleniyor' : 'Ağ kartı seçilmedi'
  const measurement = current ? `${clock.format(current.at)}, ${currentRates
    ? directions.map((direction, index) => `${direction.name} ${formatRate(currentRates[index])}`).join(', ')
    : 'Ölçüm yok'}` : emptyLabel

  function moveCursor(event: PointerEvent<HTMLDivElement>) {
    if (!hasData) return
    const bounds = event.currentTarget.getBoundingClientRect()
    const fraction = Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width))
    const at = start + fraction * (end - start)
    let low = 0
    let high = points.length - 1
    while (low < high) {
      const middle = Math.floor((low + high) / 2)
      if (points[middle].at < at) low = middle + 1
      else high = middle
    }
    const before = points[low - 1]
    const nearest = before && at - before.at < points[low].at - at ? before : points[low]
    setCursor(nearest.at)
  }

  function moveCursorByKey(event: KeyboardEvent<HTMLDivElement>) {
    if (!canNavigate) return
    const index = selectedIndex < 0 ? points.length - 1 : selectedIndex
    const before = Math.max(0, index - 1)
    const after = Math.min(points.length - 1, index + 1)
    const options: Record<string, number | undefined> = {
      ArrowLeft: before, ArrowDown: before, ArrowRight: after, ArrowUp: after,
      Home: 0, End: points.length - 1, Escape: undefined,
    }
    if (!Object.hasOwn(options, event.key)) return
    event.preventDefault()
    const target = options[event.key]
    setCursor(target === undefined ? null : points[target].at)
  }

  return (
    <section className="network-pulse" aria-labelledby={`${graphId}-title`}>
      <div className="network-pulse__header">
        <div className="network-pulse__title">
          <Activity size={17} aria-hidden="true" />
          <h2 id={`${graphId}-title`}>Trafik grafiği</h2><span className="avgNote">{windowSize} sn ort.</span>
          {iface && <span className="network-pulse__adapter" title={iface}>{iface}</span>}
        </div>
        <div className="network-pulse__legend" aria-label={selected ? `${clock.format(selected.at)} ölçümü` : 'Son ölçüm'}>
          {directions.map(({ name, icon: Icon }, index) => (
            <div className="network-pulse__stat" key={name}>
              <Icon size={13} aria-hidden="true" />
              <span>{name}</span>
              <strong>{currentRates ? formatRate(currentRates[index]) : '—'}</strong>
            </div>
          ))}
        </div>
        <div className="network-pulse__ranges" role="group" aria-label="Grafik zaman aralığı">
          {ranges.map(range => (
            <button type="button" key={range.seconds} aria-pressed={seconds === range.seconds} onClick={() => {
              setSeconds(range.seconds)
              setCursor(null)
            }}>{range.label}</button>
          ))}
        </div>
      </div>
      <div className="network-pulse__chart">
        <div className="network-pulse__scale" aria-hidden="true">
          {[scale, scale / 2, 0].map(rate => <span key={rate} style={{ top: `${y(rate)}%` }}>{formatRate(rate)}</span>)}
        </div>
        <div className="network-pulse__plot" tabIndex={canNavigate ? 0 : undefined}
          role={canNavigate ? 'slider' : 'img'} aria-label={canNavigate ? 'Trafik zaman çizelgesi' : measurement}
          aria-valuemin={canNavigate ? 0 : undefined} aria-valuemax={canNavigate ? points.length - 1 : undefined}
          aria-valuenow={canNavigate ? (selectedIndex < 0 ? points.length - 1 : selectedIndex) : undefined}
          aria-valuetext={canNavigate ? measurement : undefined}
          onPointerMove={moveCursor} onPointerDown={moveCursor}
          onPointerLeave={event => { if (event.pointerType !== 'touch') setCursor(null) }}
          onPointerCancel={() => setCursor(null)} onBlur={() => setCursor(null)} onKeyDown={moveCursorByKey}>
          <svg width="100%" height="100%" viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">
            <defs>
              {directions.map(({ color }, index) => (
                <linearGradient id={`${graphId}-fill-${index}`} key={index} x1="0" x2="0" y1="0" y2="1" gradientUnits="objectBoundingBox">
                  <stop stopColor={color} stopOpacity="0.55" />
                  <stop offset="100%" stopColor={color} stopOpacity="0.12" />
                </linearGradient>
              ))}
            </defs>
            <g className="network-pulse__grid">
              {[scale, scale / 2, 0].map(rate => <line key={rate} x1="0" y1={y(rate)} x2="1000" y2={y(rate)} />)}
              {[0, 250, 500, 750, 1000].map(tick => <line key={tick} x1={tick} y1="6" x2={tick} y2={baseline} />)}
            </g>
            {paths.map(({ key, area, line, index, color }) => (
              <g key={key}>
                <path d={area} fill={`url(#${graphId}-fill-${index})`} />
                <path d={line} fill="none" stroke={color} strokeWidth="1.5" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
              </g>
            ))}
          </svg>
          {!hasData && <div className="network-pulse__empty">{emptyLabel}</div>}
          {singlePoints.map(point => directions.map(({ color }, index) => (
            <i className="network-pulse__point" key={`${point.at}-${index}`} style={{ backgroundColor: color, left: `${x(point.at)}%`, top: `${y(point.rates[index])}%` }} />
          )))}
          {selected && hasData && <>
            {exact&&<div className="instantReadout" style={{left:x(selected.at)>50?'4%':'auto',right:x(selected.at)>50?'auto':'4%'}}>Anlık ↓ {formatRate(exact[0])} · ↑ {formatRate(exact[1])}</div>}
            <div className="network-pulse__crosshair" style={{ left: `${x(selected.at)}%` }} />
            {selectedRates && directions.map(({ color }, index) => (
              <i className="network-pulse__point" key={index} style={{ backgroundColor: color, left: `${x(selected.at)}%`, top: `${y(selectedRates[index])}%` }} />
            ))}
          </>}
        </div>
        <div className="network-pulse__times" aria-hidden="true">
          {[start, (start + end) / 2, end].map(at => <span key={at}>{last ? clock.format(at) : '—'}</span>)}
          {selected && hasData && <time style={{ left: `${x(selected.at)}%`, transform: x(selected.at) < 10 ? 'none' : x(selected.at) > 90 ? 'translateX(-100%)' : undefined }}>{clock.format(selected.at)}</time>}
        </div>
      </div>
    </section>
  )
}
