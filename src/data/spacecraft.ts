import type {SatelliteRecord} from './satellites';

export const satelliteFamilies=['Tümü','Türksat','Hot Bird','TV / yayın','ISS','Starlink','OneWeb','Navigasyon','Diğer'] as const;
export type SatelliteFamily=typeof satelliteFamilies[number];
type Identity=Pick<SatelliteRecord,'id'|'name'>;
export function searchKey(value:string){
  return value.normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toUpperCase().replace(/[^A-Z0-9]/g,'');
}
function identity(record:Identity){
  const name=searchKey(record.name);
  if(name.startsWith('TURKSAT'))return 'Türksat';
  if(name.includes('HOTBIRD'))return 'Hot Bird';
  if(record.id==='25544'||/^ISS\s*\(/i.test(record.name))return 'ISS';
  if(name.startsWith('STARLINK'))return 'Starlink';
  if(name.startsWith('ONEWEB'))return 'OneWeb';
  if(/^(ASTRA|EUTELSAT|INTELSAT|SES\d|DIRECTV|ECHOSTAR|SKYBRASIL|BSAT|NILESAT|ARABSAT|BADR\d)/.test(name))return 'TV / yayın';
  if(/^(NAVSTAR|GPS|GALILEO|BEIDOU|GLONASS|QZS)/.test(name))return 'Navigasyon';
  return 'Diğer';
}
export function matchesFamily(record:Identity,family:SatelliteFamily){
  if(family==='Tümü')return true;
  const group=identity(record);
  return family===group||(family==='TV / yayın'&&(group==='Türksat'||group==='Hot Bird'));
}
export function spacecraftModel(record:Identity){
  const group=identity(record);
  if(record.id==='25544')return 'iss';
  if(record.id==='20580')return 'hubble';
  if(group==='Starlink')return /V2\s*MINI/i.test(record.name)?'starlink-v2mini':'starlink-v1';
  if(group==='OneWeb')return 'oneweb';
  if(group==='Türksat'||group==='Hot Bird'||group==='TV / yayın')return 'broadcast';
  if(/^(NAVSTAR|GPS)/i.test(record.name))return 'gps-iii';
  return 'aqua';
}
export type SpacecraftModel=ReturnType<typeof spacecraftModel>;
