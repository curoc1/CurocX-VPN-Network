import { useMemo, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { hex, type ByteRange, type PacketInspection } from './captureFile'

type Selection = ByteRange & { id: string; label: string }
const ascii = (value: number) => value >= 32 && value <= 126 ? String.fromCharCode(value) : '·'
const includesOffset = (range: ByteRange | null, offset: number) => range !== null && offset >= range.offset && offset < range.offset + range.length

export default function PacketInspector({ inspection }: { inspection: PacketInspection }) {
  const bytePanel = useRef<HTMLDivElement>(null)
  const [picked, setPicked] = useState<Selection | null>(null)
  const [hovered, setHovered] = useState<number | null>(null)
  const offsets = useMemo(() => inspection.bytes.flatMap(row =>
    row.values.flatMap((value, i) => value === null ? [] : [row.offset + i]),
  ), [inspection])
  const [tabByte, setTabByte] = useState(offsets[0])
  const visibleInSelection = picked ? offsets.filter(offset => includesOffset(picked, offset)).length : 0
  const hexButton = (offset: number) => bytePanel.current?.querySelector<HTMLButtonElement>('[data-byte="' + offset + '"]')

  function chooseRange(range: ByteRange, id: string, label: string) {
    setPicked({ ...range, id, label })
    const first = offsets.find(offset => includesOffset(range, offset))
    if (first === undefined) return
    setTabByte(first)
    hexButton(first)?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }

  function chooseByte(offset: number) {
    setPicked({ offset, length: 1, id: 'byte', label: 'Bayt' })
    setTabByte(offset)
  }

  function moveByte(event: KeyboardEvent<HTMLButtonElement>, offset: number) {
    const index = offsets.indexOf(offset)
    const rowIndex = inspection.bytes.findIndex(row => row.offset === offset - offset % 16)
    let target: number | undefined
    switch (event.key) {
      case 'ArrowLeft': target = offsets[index - 1]; break
      case 'ArrowRight': target = offsets[index + 1]; break
      case 'Home': target = offsets[0]; break
      case 'End': target = offsets.at(-1); break
      case 'ArrowUp':
      case 'ArrowDown': {
        const row = inspection.bytes[rowIndex + (event.key === 'ArrowUp' ? -1 : 1)]
        if (row === undefined) break
        const column = offset % 16
        const nearest = row.values.reduce<number>((best, value, i) =>
          value !== null && (best < 0 || Math.abs(i - column) < Math.abs(best - column)) ? i : best, -1)
        if (nearest !== -1) target = row.offset + nearest
        break
      }
      default: return
    }
    event.preventDefault()
    if (target === undefined) return
    chooseByte(target)
    hexButton(target)?.focus()
  }

  return (
    <div className="packet-inspector">
      <section className="packet-view-card packet-inspector-fields" aria-label="Protokol başlıkları">
        <h3>Protokol başlıkları</h3>
        {inspection.layers.length === 0 && <p>Ayrıştırılabilen başlık bulunamadı.</p>}
        {inspection.layers.map(layer => {
          const id = 'layer-' + layer.offset
          return (
            <details key={id} open>
              <summary>{layer.name}</summary>
              <button type="button" className="packet-inspector-layer" aria-pressed={picked?.id === id}
                onClick={() => chooseRange(layer, id, layer.name)}>
                Başlığı vurgula <span title="Çerçeve başlangıcından bayt konumu">0x{hex(layer.offset, 4)} · {layer.length} B</span>
              </button>
              <ul>
                {layer.fields.map((field, index) => {
                  const fieldId = id + '-field-' + index
                  return <li key={fieldId}><button type="button" aria-pressed={picked?.id === fieldId}
                    data-related={includesOffset(field, picked?.offset ?? -1) && picked?.id === 'byte'}
                    onClick={() => chooseRange(field, fieldId, field.name)}>
                    <span>{field.name}</span><strong>{field.value}</strong>
                  </button></li>
                })}
              </ul>
            </details>
          )
        })}
      </section>
      <section className="packet-view-card packet-inspector-hex" aria-label="Başlık baytları">
        <div className="packet-inspector-heading"><h3>Başlık baytları</h3><span>{inspection.shown} bayt</span></div>
        <p>Hex ve ASCII görünümünde ağ başlıkları. Bir alanı veya baytı seçerek aynı konumu iki sütunda vurgulayabilirsin.</p>
        {inspection.bytes.length > 0 && <div className="packet-inspector-scroll" ref={bytePanel} onPointerLeave={() => setHovered(null)}>
          <div className="packet-inspector-row packet-inspector-colheads" aria-hidden="true">
            <span>Ofset</span><span>Hex</span><span>ASCII</span>
          </div>
          {inspection.bytes.map(row => (
            <div className="packet-inspector-row" key={row.offset}>
              <span className="packet-inspector-offset" aria-hidden="true">{hex(row.offset, 4)}</span>
              <div className="packet-inspector-hexgrid">
                {row.values.map((value, i) => {
                  const offset = row.offset + i
                  return value === null ? <span key={i} aria-hidden="true" /> :
                    <button className="packet-inspector-byte" type="button" key={i} data-byte={offset}
                      data-selected={includesOffset(picked, offset)} data-hovered={hovered === offset}
                      tabIndex={offset === tabByte ? 0 : -1}
                      aria-label={'Ofset 0x' + hex(offset, 4) + ', bayt 0x' + hex(value) + (ascii(value) === '·' || ascii(value) === ' ' ? '' : ', ASCII ' + ascii(value))}
                      onFocus={() => setTabByte(offset)} onPointerEnter={() => setHovered(offset)} onPointerLeave={() => setHovered(null)}
                      onClick={() => chooseByte(offset)} onKeyDown={event => moveByte(event, offset)}>{hex(value)}</button>
                })}
              </div>
              <div className="packet-inspector-ascii" aria-hidden="true">
                {row.values.map((value, i) => {
                  const offset = row.offset + i
                  return value === null ? <span key={i} /> : <span className="packet-inspector-byte" key={i}
                    data-selected={includesOffset(picked, offset)} data-hovered={hovered === offset}
                    onPointerEnter={() => setHovered(offset)} onPointerLeave={() => setHovered(null)}
                    onClick={() => chooseByte(offset)}>{ascii(value)}</span>
                })}
              </div>
            </div>
          ))}
        </div>}
        <p className="packet-inspector-status" aria-live="polite">
          {picked
            ? picked.label + ' · 0x' + hex(picked.offset, 4) + (picked.length > 1 ? '–0x' + hex(picked.offset + picked.length - 1, 4) : '') + ' · ' + picked.length + ' B'
              + (visibleInSelection < picked.length ? ' · ' + visibleInSelection + ' B görünür' : '')
            : 'Uygulama verileri ve çözümlenemeyen baytlar gizli.'}
        </p>
      </section>
    </div>
  )
}
