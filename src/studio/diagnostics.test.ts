import {describe,expect,it} from 'vitest'
import {
 addProbe,latencyCsv,probeAlerts,probeStats,readProbe,readWifiScan,sampleLimit,wifiOccupancy,
 type WifiRow,
} from './diagnostics'

describe('RoutePulse browser measurements',()=>{
 it('keeps only real replies or explicit ICMP losses',()=>{
  expect(readProbe({ms:0})).toBe(0)
  expect(readProbe({ms:null})).toBeNull()
  for(const payload of [{},{ms:'20'},{ms:-1},{ms:Infinity},null])expect(readProbe(payload)).toBeUndefined()
 })
 it('computes loss, p95 and jitter only between adjacent replies',()=>{
  const statistics=probeStats([0,10,null,30,50].map((ms,at)=>({ms,at})))
  expect(statistics).toEqual({count:5,dropped:1,latest:50,mean:22.5,p95:50,jitter:15,loss:20})
  expect(probeAlerts(statistics,{latency:50,jitter:14,loss:21})).toEqual({latency:true,jitter:true,loss:false})
  expect(probeStats([{at:0,ms:0},{at:1,ms:null},{at:2,ms:99}]).jitter).toBeNull()
  expect(probeStats([]).loss).toBeNull()
 })
 it('bounds history and exports UTC replies and losses separately',()=>{
  const previous=Array.from({length:sampleLimit},(_,at)=>({at,ms:at}))
  const history=addProbe(previous,{at:sampleLimit,ms:null})
  expect(history).toHaveLength(sampleLimit)
  expect(history[0].at).toBe(1)
  expect(latencyCsv('local',[{at:0,ms:0},{at:1000,ms:null}]).split('\r\n')).toEqual([
   'Zaman UTC,Hedef,Gecikme (ms),Durum',
   '1970-01-01T00:00:00.000Z,127.0.0.1,0,Yanıt alındı',
   '1970-01-01T00:00:01.000Z,127.0.0.1,,Yanıt yok',
  ])
 })
})

const row:WifiRow={ssid:'Örnek ağ',band:'2.4 GHz',channel:6,channel_width_mhz:20,rssi_dbm:-55,security:'WPA2',connected:false}

describe('AirSight channel occupancy',()=>{
 it('counts access points independently by band and primary channel',()=>{
  expect(wifiOccupancy([
   row,{...row,channel:1},row,{...row,band:'6 GHz',channel:1},{...row,channel:0},{...row,band:'Unknown'},
  ])).toEqual([
   {band:'2.4 GHz',channels:[[1,1],[6,2]]},
   {band:'6 GHz',channels:[[1,1]]},
  ])
 })
 it('validates observations and removes invalid or empty channel hints',()=>{
  const scan={backend:'wlanapi',unavailable:false,rows:[row],hints:{'2.4 GHz':[1,1,6,0,234],'5 GHz':[]}}
  expect(readWifiScan(scan)?.hints).toEqual({'2.4 GHz':[1,6]})
  expect(readWifiScan({...scan,rows:[{...row,rssi_dbm:'-55'}]})).toBeUndefined()
  expect(readWifiScan({backend:'wlanapi',unavailable:true,rows:[],hints:{}})?.unavailable).toBe(true)
 })
})
