import { describe, expect, it } from 'vitest'
import { parseCapture } from './captureFile'

const frame = new Uint8Array(54)
const header = new DataView(frame.buffer)
header.setUint16(12, 0x0800)
frame[14] = 0x45
header.setUint16(16, 40)
frame[23] = 6
frame.set([192, 0, 2, 1, 198, 51, 100, 2], 26)
header.setUint16(34, 12345)
header.setUint16(36, 443)

function pcap(little: boolean, nano: boolean) {
  const data = new Uint8Array(40 + frame.length)
  const view = new DataView(data.buffer)
  view.setUint32(0, nano ? 0xa1b23c4d : 0xa1b2c3d4, little)
  view.setUint16(4, 2, little)
  view.setUint32(20, 1, little)
  view.setUint32(24, 10, little)
  view.setUint32(28, nano ? 500_000_000 : 500_000, little)
  view.setUint32(32, frame.length, little)
  view.setUint32(36, frame.length, little)
  data.set(frame, 40)
  return data.buffer
}

function pcapng(simple: boolean, little: boolean) {
  const packetLength = simple ? 72 : 88
  const data = new Uint8Array(28 + 28 + packetLength)
  const view = new DataView(data.buffer)
  const u32 = (offset: number, value: number) => view.setUint32(offset, value, little)
  const u16 = (offset: number, value: number) => view.setUint16(offset, value, little)
  u32(0, 0x0a0d0d0a)
  u32(4, 28)
  u32(8, 0x1a2b3c4d)
  u16(12, 1)
  u32(24, 28)
  u32(28, 1)
  u32(32, 28)
  u16(36, 1)
  u32(40, 65535)
  u16(44, 9)
  u16(46, 1)
  data[48] = 9
  u32(52, 28)
  u32(56, simple ? 3 : 6)
  u32(60, packetLength)
  if (simple) {
    u32(64, frame.length)
    data.set(frame, 68)
  } else {
    u32(72, 1_500_000_000)
    u32(76, frame.length)
    u32(80, frame.length)
    data.set(frame, 84)
  }
  u32(data.length - 4, packetLength)
  return data.buffer
}

describe('local packet file parser', () => {
  it.each([[true, false], [false, false], [true, true], [false, true]])('reads PCAP endianness %s and nanosecond mode %s', (little, nano) => {
    expect(parseCapture(pcap(little, nano))).toMatchObject({
      format: 'PCAP', limited: false, packets: [{ time: 10.5, network: 'IPv4', protocol: 'TCP',
        source: '192.0.2.1', destination: '198.51.100.2', sourcePort: 12345, destinationPort: 443 }],
    })
  })

  it('uses the PCAPNG interface timestamp resolution and supports timestamp-free simple packets', () => {
    expect(parseCapture(pcapng(false, true))).toMatchObject({ format: 'PCAPNG', packets: [{ time: 1.5, protocol: 'TCP' }] })
    expect(parseCapture(pcapng(false, false)).packets[0].time).toBe(1.5)
    expect(parseCapture(pcapng(true, true)).packets[0].time).toBeNull()
  })

  it('rejects invalid and truncated captures', () => {
    expect(() => parseCapture(new ArrayBuffer(23))).toThrow()
    expect(() => parseCapture(pcap(true, false).slice(0, -1))).toThrow()
    expect(() => parseCapture(pcapng(false, true).slice(0, -1))).toThrow()
  })
})
