export type Location = { lat:number; lon:number };
export type Flow = { ip:string; country:string; code:string; city:string; count:number; protocol:string; processes:string[]; up:number|null; down:number|null; point:Location|null };
export type Snapshot = { origin:Location|null; at:string; source:string; flows:Flow[] };
type RecordData = Record<string, unknown>;
const record = (v:unknown): RecordData => typeof v==='object' && v!==null ? v as RecordData : {};
const label = (v:unknown) => typeof v==='string' ? v.trim().slice(0,120) : '';
const amount = (v:unknown) => typeof v==='number' && Number.isFinite(v) && v>=0 ? v : null;
function point(v:RecordData):Location|null {
  const {lat,lon}=v;
  return typeof lat==='number' && typeof lon==='number' && Math.abs(lat)<=90 && Math.abs(lon)<=180 ? {lat,lon} : null;
}
export function parseSnapshot(value:unknown):Snapshot {
  const data=record(value), source=label(data.source), at=label(data.generatedAt);
  if(!Array.isArray(data.flows)||data.flows.length>10000||!Number.isFinite(Date.parse(at))) throw Error('Geçerli bir CuroNet ölçüm dosyası seç.');
  if(source==='collector-unavailable') throw Error('CuroNet bağlantıları okuyamadı. Santral hizmetini kontrol et.');
  const flows:Flow[]=[];
  for(const item of data.flows){
    const f=record(item), ip=label(f.remote_ip),count=amount(f.connection_count);
    if(!ip||!count)continue;
    const processes=Array.isArray(f.process_names)?f.process_names.map(label).filter(Boolean):[label(f.process_name)].filter(Boolean);
    flows.push({ip,country:label(f.country)||'Unknown',code:label(f.countryCode),city:label(f.city),protocol:label(f.protocol),count,
      processes,point:point(f),up:source==='windows-tcp-snapshot'?null:amount(f.bytes_up),down:source==='windows-tcp-snapshot'?null:amount(f.bytes_down)});
  }
  if(data.flows.length && !flows.length)throw Error('Dosyada okunabilir bağlantı kaydı bulunamadı.');
  return {at,source,origin:point(record(data.origin)),flows:flows.sort((a,b)=>b.count-a.count)};
}
const region=new Intl.DisplayNames(['tr'],{type:'region'});
export const countryLabel=(f:Flow)=>/^[A-Z]{2}$/.test(f.code)?region.of(f.code)||f.country:f.country==='Unknown'?'Konumu bilinmiyor':f.country;
export function groupFlows(flows:Flow[]){
  const groups=new Map<string,Flow[]>();
  for(const f of flows){const name=countryLabel(f);if(!groups.has(name))groups.set(name,[]);groups.get(name)!.push(f);}
  return [...groups].map(([name,rows])=>({name,rows,total:rows.reduce((sum,f)=>sum+f.count,0)})).sort((a,b)=>b.total-a.total);
}
