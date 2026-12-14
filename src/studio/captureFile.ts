export type Packet = {
  index: number
  time: number | null
  size: number
  captured: number
  link: number
  network: string
  protocol: string
  source: string
  destination: string
  sourcePort?: number
  destinationPort?: number
}
export type Capture = { format: 'PCAP' | 'PCAPNG'; packets: Packet[]; limited: boolean }
export const captureLimit = 32 * 1024 * 1024
const packetLimit = 50_000

function metadata(view: DataView, index: number, time: number | null, size: number, link: number): Packet {
  const row: Packet = { index, time, size, captured: view.byteLength, link, network: '—', protocol: 'Diğer', source: '—', destination: '—' }
  const u8 = (i: number) => view.getUint8(i)
  const u16 = (i: number) => view.getUint16(i)
  const has = (i: number, count: number) => i >= 0 && i + count <= view.byteLength
  const address = (start: number, count: number, hex = false) => {
    const parts = Array.from({ length: count }, (_, i) => hex ? u16(start + i * 2).toString(16) : String(u8(start + i)))
    if (!hex) return parts.join('.')
    let bestStart = -1, bestLength = 1
    for (let i = 0; i < parts.length;) {
      if (parts[i] !== '0') { i++; continue }
      const start = i
      while (parts[i] === '0') i++
      if (i - start > bestLength) { bestStart = start; bestLength = i - start }
    }
    return bestStart < 0 ? parts.join(':') : parts.slice(0, bestStart).join(':') + '::' + parts.slice(bestStart + bestLength).join(':')
  }
  let start = 0, type = 0
  if (link === 1 && has(0, 14)) {
    start = 14
    type = u16(12)
  } else if (link === 113 && has(0, 16)) {
    start = 16
    type = u16(14)
  } else if (link === 276 && has(0, 20)) {
    start = 20
    type = u16(0)
  } else if (link === 101 || link === 12 || link === 228 || link === 229 || link === 0 || link === 108) {
    start = link === 0 || link === 108 ? 4 : 0
    if (has(start, 1)) type = u8(start) >> 4 === 6 ? 0x86dd : u8(start) >> 4 === 4 ? 0x0800 : 0
  }
  for (let tags = 0; tags < 8 && (type === 0x8100 || type === 0x88a8) && has(start, 4); tags++) {
    type = u16(start + 2)
    start += 4
  }
  let transport = -1
  let packetEnd = view.byteLength
  if (type === 0x0806) {
    row.network = row.protocol = 'ARP'
    if (has(start, 8) && u16(start + 2) === 0x0800 && u8(start + 5) === 4) {
      const macLength = u8(start + 4)
      if (has(start, 16 + 2 * macLength)) {
        row.source = address(start + 8 + macLength, 4)
        row.destination = address(start + 12 + 2 * macLength, 4)
      }
    }
  } else if (type === 0x0800) {
    row.network = row.protocol = 'IPv4'
    if (!has(start, 20) || u8(start) >> 4 !== 4) return row
    const length = (u8(start) & 15) * 4
    const total = u16(start + 2)
    if (length < 20 || total < length || !has(start, length)) return row
    row.source = address(start + 12, 4)
    row.destination = address(start + 16, 4)
    if ((u16(start + 6) & 0x1fff) !== 0) return row
    transport = u8(start + 9)
    packetEnd = Math.min(packetEnd, start + total)
    start += length
  } else if (type === 0x86dd) {
    row.network = row.protocol = 'IPv6'
    if (!has(start, 40) || u8(start) >> 4 !== 6) return row
    row.source = address(start + 8, 8, true)
    row.destination = address(start + 24, 8, true)
    transport = u8(start + 6)
    const length = u16(start + 4)
    packetEnd = Math.min(packetEnd, start + 40 + length)
    start += 40
    for (let ext = 0; ext < 8 && [0, 43, 44, 51, 60].includes(transport); ext++) {
      if (start + 8 > packetEnd || (transport === 44 && (u16(start + 2) & 0xfff8) !== 0)) return row
      const length = transport === 44 ? 8 : transport === 51 ? (u8(start + 1) + 2) * 4 : (u8(start + 1) + 1) * 8
      transport = u8(start)
      start += length
    }
  }
  const label = ({ 6: 'TCP', 17: 'UDP', 1: 'ICMP', 58: 'ICMPv6', 47: 'GRE', 50: 'ESP', 132: 'SCTP' } as Record<number, string>)[transport]
  if (label) row.protocol = label
  if ((transport === 6 || transport === 17 || transport === 132) && start + 4 <= packetEnd) {
    row.sourcePort = u16(start)
    row.destinationPort = u16(start + 2)
  }
  return row
}

export function parseCapture(buffer: ArrayBuffer): Capture {
  if (buffer.byteLength > captureLimit) throw new Error('Dosya 32 MiB sınırını aşıyor.')
  const view = new DataView(buffer)
  const bad = () => new Error('Dosya biçimi geçersiz veya kayıt eksik.')
  const packets: Packet[] = []
  const end = buffer.byteLength
  if (end < 4) throw bad()
  const magic = view.getUint32(0)
  const pcapng = magic === 0x0a0d0d0a
  let at = pcapng ? 0 : 24
  let le = magic === 0xd4c3b2a1 || magic === 0x4d3cb2a1
  const nanos = magic === 0xa1b23c4d || magic === 0x4d3cb2a1
  const uint = (offset: number) => view.getUint32(offset, le)
  const short = (offset: number) => view.getUint16(offset, le)
  let interfaces: { link: number; resolution: number; offset: number; snap: number }[] = []
  const push = (offset: number, captured: number, original: number, link: number, time: number | null) => {
    packets.push(metadata(new DataView(buffer, offset, captured), packets.length + 1, time, original, link))
  }
  if (!pcapng) {
    if (end < 24 || ![0xa1b2c3d4, 0xd4c3b2a1, 0xa1b23c4d, 0x4d3cb2a1].includes(magic) || short(4) !== 2) throw bad()
    const link = uint(20) & 0xffff
    const resolution = nanos ? 1e9 : 1e6
    while (at < end && packets.length < packetLimit) {
      if (at + 16 > end) throw bad()
      const captured = uint(at + 8), original = uint(at + 12)
      const fraction = uint(at + 4)
      if (at + 16 + captured > end || captured > original || fraction >= resolution) throw bad()
      push(at + 16, captured, original, link, uint(at) + fraction / resolution)
      at += 16 + captured
    }
    return { format: 'PCAP', packets, limited: at < end }
  }
  while (at < end && packets.length < packetLimit) {
    if (at + 12 > end) throw bad()
    const section = view.getUint32(at) === 0x0a0d0d0a
    if (section) {
      const order = view.getUint32(at + 8)
      if (order !== 0x1a2b3c4d && order !== 0x4d3c2b1a) throw bad()
      le = order === 0x4d3c2b1a
      interfaces = []
    }
    const kind = uint(at), length = uint(at + 4), boundary = at + length - 4
    if (length < 12 || length % 4 !== 0 || at + length > end || uint(boundary) !== length || (section && length < 28)) throw bad()
    if (kind === 1) {
      if (length < 20 || interfaces.length >= 4096) throw bad()
      let resolution = 1e-6, offset = 0
      for (let option = at + 16; option + 4 <= boundary;) {
        const code = short(option), bytes = short(option + 2)
        if (!code) break
        const data = option + 4
        if (data + bytes > boundary) throw bad()
        if (code === 9 && bytes === 1) {
          const value = view.getUint8(data)
          resolution = value & 128 ? 2 ** -(value & 127) : 10 ** -value
        }
        if (code === 14 && bytes === 8) offset = Number(view.getBigInt64(data, le))
        option = data + Math.ceil(bytes / 4) * 4
      }
      interfaces.push({ link: short(at + 8), resolution, offset, snap: uint(at + 12) })
    } else if (kind === 6 || kind === 2) {
      if (length < 32) throw bad()
      const adapter = interfaces[kind === 2 ? short(at + 8) : uint(at + 8)]
      const captured = uint(at + 20), original = uint(at + 24)
      if (!adapter || at + 28 + Math.ceil(captured / 4) * 4 > boundary || captured > original) throw bad()
      const time = adapter.offset + (uint(at + 12) * 2 ** 32 + uint(at + 16)) * adapter.resolution
      push(at + 28, captured, original, adapter.link, time)
    } else if (kind === 3) {
      const adapter = interfaces[0]
      if (!adapter || length < 16) throw bad()
      const original = uint(at + 8)
      const captured = Math.min(original, adapter.snap || original)
      if (at + 12 + Math.ceil(captured / 4) * 4 > boundary) throw bad()
      push(at + 12, captured, original, adapter.link, null)
    }
    at += length
  }
  return { format: 'PCAPNG', packets, limited: at < end }
}
