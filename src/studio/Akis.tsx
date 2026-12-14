import {average,averageSeconds,curve} from './series'
import { useId, useMemo, useState } from 'react';
import { Activity, ArrowDown, ArrowUp, ChevronDown } from 'lucide-react';
import './Akis.css';

type Sample = { at: number; interfaces: { name: string; rates: number[] }[] };
type Props = { samples: Sample[]; iface: string; onSelect: (name: string) => void };

const windows = [1, 5, 15];
const units = ['B', 'kB', 'MB', 'GB', 'TB', 'PB'];
const integer = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 });
const time = new Intl.DateTimeFormat('tr-TR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const width = 300;
const height = 88;
const baseline = height - 4;
const inset = 3;
const gap = 3_500;
const directions = [
  { label: 'İndirme', color: 'down', icon: ArrowDown },
  { label: 'Gönderme', color: 'up', icon: ArrowUp },
];

function amount(value: number, asRate = false) {
  let unit = 0;
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000;
    unit++;
  }
  return `${(unit ? decimal : integer).format(value)} ${units[unit]}${asRate ? '/sn' : ''}`;
}

function validRate(value: number | undefined) {
  return value !== undefined && Number.isFinite(value) && value >= 0 ? value : null;
}

export default function Akis({ samples, iface, onSelect }: Props) {
  const [minutes, setMinutes] = useState(1);
  const titleId = useId();
  const adapterId = useId();
  const latest = samples.at(-1);
  const adapters = latest?.interfaces ?? [];
  const current = adapters.find((adapter) => adapter.name === iface) ?? adapters[0];
  const selected = current?.name;
  const end = latest?.at ?? 0;
  const start = end - minutes * 60_000;

  const series = useMemo(() => {
    const points = samples.slice(-900).filter(({ at }) => at >= start && at <= end).map((sample) => {
      const rates = sample.interfaces.find(({ name }) => name === selected)?.rates;
      return { at: sample.at, values: [validRate(rates?.[0]), validRate(rates?.[1])] };
    });
    const smoothed=[0,1].map(k=>average(points.map(p=>({at:p.at,value:p.values[k]})),averageSeconds(minutes*60)))
    let peak = 1;
    for(const rates of smoothed)for(const value of rates)peak=Math.max(peak,(value??0)*1.12)

    return [0, 1].map((direction) => {
      let total = 0;
      let measured = false;
      const segments: { x: number; y: number }[][] = [];
      let segment: { x: number; y: number }[] = [];
      for (let index = 0; index < points.length; index++) {
        const point = points[index];
        const previous = points[index - 1];
        const elapsed = previous ? point.at - previous.at : 0;
        const rate = point.values[direction];
        const continues = elapsed > 0 && elapsed <= gap && previous?.values[direction] != null;
        if (rate === null || !continues) segment = [];
        if (rate === null) continue;
        if (!segment.length) segments.push(segment);
        segment.push({ x: inset + (point.at - start) / (end - start) * (width - 2 * inset), y: baseline - smoothed[direction][index]! / peak * (baseline - 5) });
        if (continues) {
          total += rate * elapsed / 1000;
          measured = true;
        }
      }
      return { segments, total: measured ? total : null };
    });
  }, [samples, selected, start, end]);

  const hasMeasurements = series.some(({ segments }) => segments.length > 0);

  return (
    <section className="nws-akis" aria-labelledby={titleId}>
      <header className="nws-akis__header">
        <span className="nws-akis__icon"><Activity size={17} aria-hidden="true" /></span>
        <div>
          <div className="nws-akis__name">Akış</div>
          <h2 id={titleId}>Bağdaştırıcı hızları</h2>
        </div>
      </header>

      <label className="nws-akis__label" htmlFor={adapterId}>Bağdaştırıcı</label>
      <div className="nws-akis__select">
        <select id={adapterId} value={selected ?? ''} disabled={!adapters.length} onChange={(event) => onSelect(event.target.value)}>
          {!adapters.length && <option value="">{latest ? 'Etkin bağdaştırıcı yok' : 'Ölçüm bekleniyor'}</option>}
          {adapters.map(({ name }) => <option value={name} key={name}>{name}</option>)}
        </select>
        <ChevronDown size={16} aria-hidden="true" />
      </div>

      <div className="nws-akis__rates">
        {directions.map(({ label, color, icon: Icon }, index) => {
          const value = validRate(current?.rates[index]);
          return (
            <div className={`nws-akis__rate nws-akis__${color}`} key={color}>
              <span><Icon size={13} aria-hidden="true" /> {label}</span>
              <strong>{value === null ? '—' : amount(value, true)}</strong>
            </div>
          );
        })}
      </div>

      <div className="nws-akis__interval">
        <span>Hız geçmişi</span>
        <div role="group" aria-label="Grafik zaman aralığı">
          {windows.map((window) => (
            <button type="button" key={window} aria-pressed={minutes === window} onClick={() => setMinutes(window)}>{window} dk</button>
          ))}
        </div>
      </div>

      <div className="avgNote">Grafik · {averageSeconds(minutes*60)} sn ortalama</div>
      <div className="nws-akis__chart">
        <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" role="img" aria-label={`Son ${minutes} dakikanın indirme ve gönderme hızları`}>
          {[5, 31, 57, baseline].map((y) => <line className="nws-akis__grid" key={y} x1={0} x2={width} y1={y} y2={y} />)}
          {series.map(({ segments }, index) => (
            <g className={`nws-akis__${directions[index].color}`} key={directions[index].color}>
              {segments.map((segment, segmentIndex) => {
                const coordinates=curve(segment);
                const first = segment[0];
                const last = segment[segment.length - 1];
                return segment.length === 1 ? <circle key={segmentIndex} cx={first.x} cy={first.y} r={1.75} fill="currentColor" /> : (
                  <g key={segmentIndex}>
                    <path d={`${coordinates} L ${last.x} ${baseline} L ${first.x} ${baseline} Z`} fill="currentColor" opacity={0.26} />
                    <path d={coordinates} fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
                  </g>
                );
              })}
            </g>
          ))}
        </svg>
        {!hasMeasurements && <span className="nws-akis__chart-empty">{latest ? 'Grafik için ölçüm yok' : 'İlk ölçüm bekleniyor'}</span>}
      </div>

      <div className="nws-akis__totals" aria-label="Seçili aralıktaki yaklaşık trafik toplamı">
        <span>Aralık toplamı</span>
        {directions.map(({ label, color, icon: Icon }, index) => {
          const value = series[index].total;
          return (
            <span className={`nws-akis__${color}`} key={color} aria-label={`${label} toplamı ${value === null ? 'ölçülmedi' : amount(value)}`}>
              <Icon size={12} aria-hidden="true" /> {value === null ? '—' : `≈ ${amount(value)}`}
            </span>
          );
        })}
      </div>
      {latest && Number.isFinite(end) && <footer className="nws-akis__footer">Son ölçüm <time dateTime={new Date(end).toISOString()}>{time.format(end)}</time></footer>}
    </section>
  );
}
