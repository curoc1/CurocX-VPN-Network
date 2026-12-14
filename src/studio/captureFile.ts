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
export type ByteRange = { offset: number; length: number }
export type PacketField = ByteRange & { name: string; value: string }
export type PacketLayer = ByteRange & { name: string; fields: PacketField[] }
export type ByteRow = { offset: number; values: (number | null)[] }
export type PacketInspection = { layers: PacketLayer[]; bytes: ByteRow[]; shown: number }
export type Capture = {
  format: 'PCAP' | 'PCAPNG'; packets: Packet[]; limited: boolean;
  inspect: (packetNumber: number) => PacketInspection | null;
}
export const captureLimit = 32 * 1024 * 1024
const packetLimit = 50_000
export const hex = (value: number, digits = 2) => value.toString(16).padStart(digits, '0')
const hexValue = (value: number, digits = 4) => '0x' + hex(value, digits)
const field = (name: string, value: string | number, offset: number, length = 1): PacketField => ({ name, value: String(value), offset, length })
const transports: Record<number, string> = { 6: 'TCP', 17: 'UDP', 1: 'ICMP', 58: 'ICMPv6', 47: 'GRE', 50: 'ESP', 132: 'SCTP' }
const extensionHeaders: Record<number, string> = { 0: 'Hop-by-Hop', 43: 'Yönlendirme', 44: 'Parçalama', 51: 'AH', 60: 'Hedef seçenekleri' }
const tcpFlags = ['FIN', 'SYN', 'RST', 'PSH', 'ACK', 'URG', 'ECE', 'CWR', 'AE']

function metadata(view: DataView, index: number, time: number | null, size: number, link: number,
  inspect?: (layer: PacketLayer, revealedLength: number) => void): Packet {
  const row: Packet = { index, time, size, captured: view.byteLength, link, network: '—', protocol: 'Diğer', source: '—', destination: '—' }
  const u8 = (i: number) => view.getUint8(i)
  const u16 = (i: number) => view.getUint16(i)
  const u32 = (i: number) => view.getUint32(i)
  const has = (i: number, count: number) => i >= 0 && i + count <= view.byteLength
  const mac = (i: number) => Array.from({ length: 6 }, (_, j) => hex(u8(i + j))).join(':')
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
    inspect?.({ name: type <= 1500 ? 'IEEE 802.3' : 'Ethernet II', offset: 0, length: 14, fields: [
      field('Hedef MAC', mac(0), 0, 6), field('Kaynak MAC', mac(6), 6, 6),
      type <= 1500 ? field('Uzunluk', type + ' B', 12, 2) : field('EtherType', hexValue(type), 12, 2),
    ] }, 14)
  } else if (link === 113 && has(0, 16)) {
    start = 16
    type = u16(14)
    inspect?.({ name: 'Linux SLL', offset: 0, length: 16, fields: [
      field('Paket türü', u16(0), 0, 2), field('Donanım türü', u16(2), 2, 2), field('Adres uzunluğu', u16(4), 4, 2),
      field('Protokol', hexValue(type), 14, 2),
    ] }, 16)
  } else if (link === 276 && has(0, 20)) {
    start = 20
    type = u16(0)
    inspect?.({ name: 'Linux SLL2', offset: 0, length: 20, fields: [
      field('Protokol', hexValue(type), 0, 2), field('Arayüz indeksi', u32(4), 4, 4), field('Donanım türü', u16(8), 8, 2),
      field('Paket türü', u8(10), 10), field('Adres uzunluğu', u8(11), 11),
    ] }, 20)
  } else if (link === 101 || link === 12 || link === 228 || link === 229 || link === 0 || link === 108) {
    start = link === 0 || link === 108 ? 4 : 0
    if (start && has(0, 4)) inspect?.({ name: 'Loopback', offset: 0, length: 4, fields: [
      field('Adres ailesi', link === 0 && u32(0) > 0xffff ? view.getUint32(0, true) : u32(0), 0, 4),
    ] }, 4)
    if (has(start, 1)) type = u8(start) >> 4 === 6 ? 0x86dd : u8(start) >> 4 === 4 ? 0x0800 : 0
  }
  for (let tags = 0; tags < 8 && (type === 0x8100 || type === 0x88a8) && has(start, 4); tags++) {
    type = u16(start + 2)
    inspect?.({ name: 'VLAN', offset: start, length: 4, fields: [
      field('VLAN kimliği', u16(start) & 0x0fff, start, 2), field('Öncelik', u16(start) >> 13, start, 2),
      field('EtherType', hexValue(type), start + 2, 2),
    ] }, 4)
    start += 4
  }
  let transport = -1
  let packetEnd = view.byteLength
  if (type === 0x0806) {
    row.network = row.protocol = 'ARP'
    if (has(start, 8)) {
      const macLength = u8(start + 4)
      const addresses = u16(start + 2) === 0x0800 && u8(start + 5) === 4 && has(start, 16 + 2 * macLength)
      const standard = addresses && macLength === 6
      if (addresses) {
        row.source = address(start + 8 + macLength, 4)
        row.destination = address(start + 12 + 2 * macLength, 4)
      }
      const length = standard ? 28 : 8
      inspect?.({ name: 'ARP', offset: start, length, fields: [
        field('Donanım türü', u16(start), start, 2), field('Protokol türü', hexValue(u16(start + 2)), start + 2, 2),
        field('İşlem kodu', u16(start + 6), start + 6, 2),
        ...(standard ? [field('Gönderen MAC', mac(start + 8), start + 8, 6), field('Gönderen IP', row.source, start + 14, 4),
          field('Hedef MAC', mac(start + 18), start + 18, 6), field('Hedef IP', row.destination, start + 24, 4)] : []),
      ] }, length)
    }
  } else if (type === 0x0800) {
    row.network = row.protocol = 'IPv4'
    if (!has(start, 20) || u8(start) >> 4 !== 4) return row
    const length = (u8(start) & 15) * 4
    const total = u16(start + 2)
    if (length < 20 || total < length) return row
    row.source = address(start + 12, 4)
    row.destination = address(start + 16, 4)
    inspect?.({ name: 'IPv4', offset: start, length, fields: [
      field('Sürüm', 4, start), field('Başlık uzunluğu', length + ' B', start),
      field('DSCP', u8(start + 1) >> 2, start + 1), field('Toplam uzunluk', total + ' B', start + 2, 2),
      field('Kimlik', hexValue(u16(start + 4)), start + 4, 2), field('Parça ofseti', (u16(start + 6) & 8191) * 8 + ' B', start + 6, 2),
      field('TTL', u8(start + 8), start + 8), field('Protokol numarası', u8(start + 9), start + 9),
      field('Başlık sağlama toplamı', hexValue(u16(start + 10)), start + 10, 2),
      field('Kaynak IP', row.source, start + 12, 4), field('Hedef IP', row.destination, start + 16, 4),
    ] }, 20)
    if (!has(start, length) || (u16(start + 6) & 0x1fff) !== 0) return row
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
    inspect?.({ name: 'IPv6', offset: start, length: 40, fields: [
      field('Sürüm', 6, start), field('Trafik sınıfı', (u32(start) >>> 20) & 255, start, 2),
      field('Akış etiketi', hexValue(u32(start) & 0xfffff, 5), start + 1, 3),
      field('Yük uzunluğu', length + ' B', start + 4, 2), field('Sonraki başlık', transport, start + 6),
      field('Atlama sınırı', u8(start + 7), start + 7),
      field('Kaynak IP', row.source, start + 8, 16), field('Hedef IP', row.destination, start + 24, 16),
    ] }, 40)
    packetEnd = Math.min(packetEnd, start + 40 + length)
    start += 40
    for (let ext = 0; ext < 8 && extensionHeaders[transport]; ext++) {
      if (start + 8 > packetEnd) return row
      const extent = transport === 44 ? 8 : transport === 51 ? (u8(start + 1) + 2) * 4 : (u8(start + 1) + 1) * 8
      if (start + extent > packetEnd || (transport === 51 && extent < 12)) return row
      const fragment = transport === 44
      inspect?.({ name: 'IPv6 ' + extensionHeaders[transport], offset: start, length: extent, fields: [
        field('Sonraki başlık', u8(start), start),
        ...(fragment ? [field('Parça ofseti', (u16(start + 2) & 0xfff8) + ' B', start + 2, 2), field('Kimlik', hexValue(u32(start + 4), 8), start + 4, 4)] :
          [field('Başlık uzunluğu', extent + ' B', start + 1)]),
      ] }, fragment ? 8 : 2)
      if (fragment && (u16(start + 2) & 0xfff8) !== 0) return row
      transport = u8(start)
      start += extent
    }
  }
  const label = transports[transport]
  if (label) row.protocol = label
  if ((transport === 6 || transport === 17 || transport === 132) && start + 4 <= packetEnd) {
    row.sourcePort = u16(start)
    row.destinationPort = u16(start + 2)
  }
  if (!inspect || !label) return row
  const hasTransport = (length: number) => start + length <= packetEnd
  const ports = () => [field('Kaynak portu', row.sourcePort!, start, 2), field('Hedef portu', row.destinationPort!, start + 2, 2)]
  if (transport === 6 && hasTransport(20)) {
    const length = (u8(start + 12) >> 4) * 4
    if (length >= 20) {
      const flags = u16(start + 12) & 0x1ff
      inspect({ name: label, offset: start, length: Math.min(length, packetEnd - start), fields: [
        ...ports(), field('Sıra numarası', u32(start + 4), start + 4, 4), field('Onay numarası', u32(start + 8), start + 8, 4),
        field('Başlık uzunluğu', length + ' B', start + 12),
        field('Bayraklar', tcpFlags.filter((_, bit) => flags & (1 << bit)).join(' · ') || '—', start + 12, 2),
        field('Pencere', u16(start + 14), start + 14, 2), field('Sağlama toplamı', hexValue(u16(start + 16)), start + 16, 2),
        field('Acil işaretçi', u16(start + 18), start + 18, 2),
      ] }, 20)
    }
  } else if (transport === 17 && hasTransport(8)) {
    inspect({ name: label, offset: start, length: 8, fields: [
      ...ports(), field('Datagram uzunluğu', u16(start + 4) + ' B', start + 4, 2), field('Sağlama toplamı', hexValue(u16(start + 6)), start + 6, 2),
    ] }, 8)
  } else if (transport === 132 && hasTransport(12)) {
    inspect({ name: label, offset: start, length: 12, fields: [
      ...ports(), field('Doğrulama etiketi', hexValue(u32(start + 4), 8), start + 4, 4), field('CRC32c', hexValue(u32(start + 8), 8), start + 8, 4),
    ] }, 12)
  } else if ((transport === 1 || transport === 58) && hasTransport(4)) {
    const echo = hasTransport(8) && (transport === 1 ? [0, 8] : [128, 129]).includes(u8(start))
    const length = echo ? 8 : 4
    inspect({ name: label, offset: start, length, fields: [
      field('Tür', u8(start), start), field('Kod', u8(start + 1), start + 1), field('Sağlama toplamı', hexValue(u16(start + 2)), start + 2, 2),
      ...(echo ? [field('Yankı kimliği', u16(start + 4), start + 4, 2), field('Sıra numarası', u16(start + 6), start + 6, 2)] : []),
    ] }, length)
  } else if (transport === 47 && hasTransport(4)) {
    inspect({ name: label, offset: start, length: 4, fields: [
      field('Bayraklar ve sürüm', hexValue(u16(start)), start, 2), field('Protokol türü', hexValue(u16(start + 2)), start + 2, 2),
    ] }, 4)
  } else if (transport === 50 && hasTransport(8)) {
    inspect({ name: label, offset: start, length: 8, fields: [
      field('Güvenlik parametre indeksi', hexValue(u32(start), 8), start, 4), field('Sıra numarası', u32(start + 4), start + 4, 4),
    ] }, 8)
  } else if (row.sourcePort !== undefined && row.destinationPort !== undefined) {
    inspect({ name: label, offset: start, length: 4, fields: ports() }, 4)
  }
  return row
}

function inspectPacket(view: DataView, packet: Packet): PacketInspection {
  const layers: PacketLayer[] = []
  const rows = new Map<number, ByteRow>()
  let shown = 0
  metadata(view, packet.index, packet.time, packet.size, packet.link, (layer, revealedLength) => {
    layers.push(layer)
    const end = Math.min(view.byteLength, layer.offset + revealedLength)
    for (let offset = layer.offset; offset < end; offset++) {
      const line = offset - offset % 16
      let row = rows.get(line)
      if (!row) {
        row = { offset: line, values: Array<null>(16).fill(null) }
        rows.set(line, row)
      }
      if (row.values[offset - line] === null) shown++
      row.values[offset - line] = view.getUint8(offset)
    }
  })
  return { layers, bytes: [...rows.values()], shown }
}

export function parseCapture(buffer: ArrayBuffer): Capture {
  if (buffer.byteLength > captureLimit) throw new Error('Dosya 32 MiB sınırını aşıyor.')
  const view = new DataView(buffer)
  const bad = () => new Error('Dosya biçimi geçersiz veya kayıt eksik.')
  const packets: Packet[] = []
  const offsets: number[] = []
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
    offsets.push(offset)
  }
  const inspect = (packetNumber: number) => {
    const packet = packets[packetNumber - 1]
    if (!packet) return null
    return inspectPacket(new DataView(buffer, offsets[packetNumber - 1], packet.captured), packet)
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
    return { format: 'PCAP', packets, limited: at < end, inspect }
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
  return { format: 'PCAPNG', packets, limited: at < end, inspect }
}
