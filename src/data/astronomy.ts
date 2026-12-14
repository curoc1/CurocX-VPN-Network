/** Curated NASA / USGS snapshot. Distances and periods are mean values, not live ephemerides. */
export const ASTRONOMY_ACCESSED = '2026-09-12';
export const NASA_FACTS_URL = 'https://nssdc.gsfc.nasa.gov/planetary/factsheet/';

export interface PlanetData {
  id: string;
  name: string;
  englishName: string;
  kind: string;
  diameterKm: number;
  /** Solar day, in Earth hours; not the sidereal rotation period. */
  dayHours: number;
  /** For the Moon, the orbit is around Earth. */
  orbitalDays: number;
  /** Mean heliocentric distance, except the Moon's geocentric distance. */
  distanceMillionKm: number;
  distanceFrom: 'sun' | 'earth';
  description: string;
  color: string;
  source: string;
  url: string;
  accessed: string;
  meanTemperatureC: number;
  gravity: number;
  surfaceNote: string;
}

const source = { source: 'NASA NSSDCA · Planetary Fact Sheet', url: NASA_FACTS_URL, accessed: ASTRONOMY_ACCESSED };

export const planets: PlanetData[] = [
  { id: 'mercury', name: 'Merkür', englishName: 'Mercury', kind: 'Karasal gezegen', diameterKm: 4879, dayHours: 4222.6, orbitalDays: 88, distanceMillionKm: 57.9, distanceFrom: 'sun', description: 'Güneş’e en yakın gezegen. Küçük, kayalık dünyasında bir güneş günü iki yıl sürer.', color: '#b1a698', meanTemperatureC: 167, gravity: 3.7, surfaceNote: 'Kraterli yüzey · Sanatsal görselleştirme', ...source },
  { id: 'venus', name: 'Venüs', englishName: 'Venus', kind: 'Karasal gezegen', diameterKm: 12104, dayHours: 2802, orbitalDays: 224.7, distanceMillionKm: 108.2, distanceFrom: 'sun', description: 'Yoğun atmosferin altında çok sıcak bir dünya. Güneş Sistemi’nin en sıcak gezegenidir.', color: '#e0b474', meanTemperatureC: 464, gravity: 8.9, surfaceNote: 'Bulut örtüsü · Sanatsal görselleştirme', ...source },
  { id: 'earth', name: 'Dünya', englishName: 'Earth', kind: 'Karasal gezegen', diameterKm: 12756, dayHours: 24, orbitalDays: 365.2, distanceMillionKm: 149.6, distanceFrom: 'sun', description: 'Okyanusları, kıtaları ve ince atmosferiyle yaşamın bilinen tek evi.', color: '#75aabf', meanTemperatureC: 15, gravity: 9.8, surfaceNote: 'Güneş Sistemi görünümü · Sanatsal görselleştirme', ...source },
  { id: 'mars', name: 'Mars', englishName: 'Mars', kind: 'Karasal gezegen', diameterKm: 6792, dayHours: 24.7, orbitalDays: 687, distanceMillionKm: 228, distanceFrom: 'sun', description: 'Kızıl gezegen. İnce atmosferi, soğuk çölleri ve kutup buzlarıyla kayalık bir dünya.', color: '#cf754a', meanTemperatureC: -65, gravity: 3.7, surfaceNote: 'Kayalık yüzey · Sanatsal görselleştirme', ...source },
  { id: 'jupiter', name: 'Jüpiter', englishName: 'Jupiter', kind: 'Gaz devi', diameterKm: 142984, dayHours: 9.9, orbitalDays: 4331, distanceMillionKm: 778.5, distanceFrom: 'sun', description: 'Güneş Sistemi’nin en büyük gezegeni. Hızlı dönüşü bulutlarını geniş kuşaklar halinde biçimlendirir.', color: '#caa88a', meanTemperatureC: -110, gravity: 23.1, surfaceNote: 'Bulut kuşakları · Sanatsal görselleştirme', ...source },
  { id: 'saturn', name: 'Satürn', englishName: 'Saturn', kind: 'Gaz devi', diameterKm: 120536, dayHours: 10.7, orbitalDays: 10747, distanceMillionKm: 1432, distanceFrom: 'sun', description: 'Buz ve kaya parçalarından oluşan görkemli halkalarıyla çevrili gaz devi.', color: '#c6b48c', meanTemperatureC: -140, gravity: 9, surfaceNote: 'Halkalar ve bulutlar · Sanatsal görselleştirme', ...source },
  { id: 'uranus', name: 'Uranüs', englishName: 'Uranus', kind: 'Buz devi', diameterKm: 51118, dayHours: 17.2, orbitalDays: 30589, distanceMillionKm: 2867, distanceFrom: 'sun', description: 'Belirgin eksen eğikliğiyle yan yatmış gibi dönen soluk mavi buz devi.', color: '#a0cace', meanTemperatureC: -195, gravity: 8.7, surfaceNote: 'Üst atmosfer · Sanatsal görselleştirme', ...source },
  { id: 'neptune', name: 'Neptün', englishName: 'Neptune', kind: 'Buz devi', diameterKm: 49528, dayHours: 16.1, orbitalDays: 59800, distanceMillionKm: 4515, distanceFrom: 'sun', description: 'Güneş’ten en uzaktaki gezegen. Soğuk atmosferinde güçlü rüzgârlar eser.', color: '#5e83bd', meanTemperatureC: -200, gravity: 11, surfaceNote: 'Üst atmosfer · Sanatsal görselleştirme', ...source },
  { id: 'pluto', name: 'Plüton', englishName: 'Pluto', kind: 'Cüce gezegen', diameterKm: 2376, dayHours: 153.3, orbitalDays: 90560, distanceMillionKm: 5906.4, distanceFrom: 'sun', description: 'Kuiper Kuşağı’nda buzlu bir cüce gezegen. Güneş çevresindeki yolculuğu yaklaşık 248 yıl sürer.', color: '#bba99b', meanTemperatureC: -225, gravity: 0.7, surfaceNote: 'Buzlu yüzey · Sanatsal görselleştirme', ...source },
  { id: 'moon', name: 'Ay', englishName: 'Moon', kind: 'Doğal uydu', diameterKm: 3475, dayHours: 708.7, orbitalDays: 27.3, distanceMillionKm: 0.384, distanceFrom: 'earth', description: 'Dünya’nın doğal uydusu. Kraterler ve koyu lav düzlükleri, milyarlarca yıllık geçmişini korur.', color: '#b7b9bb', meanTemperatureC: -20, gravity: 1.6, surfaceNote: 'Krater konumları: USGS / IAU · Sanatsal yüzey', ...source },
];

export const planetById: Record<string, PlanetData> = Object.fromEntries(planets.map(planet => [planet.id, planet]));

export interface MoonFeature {
  id: string;
  name: string;
  lat: number;
  /** East-positive longitude, normalized to [-180, 180]. */
  lon: number;
  diameterKm: number;
  source: string;
  url: string;
  accessed: string;
  kind: 'crater' | 'mare' | 'oceanus';
  description: string;
  /** Editorial label priority; smaller features appear as the camera approaches. */
  labelTier: 0 | 1 | 2;
}

const moonSource = { source: 'USGS / IAU · Gazetteer', accessed: '2026-09-16' };
const mareUrl = 'https://planetarynames.wr.usgs.gov/SearchResults?Feature+Type=25_Mare%2C+maria&Target=16_Moon';
const crater = (id: string, name: string, lat: number, lon: number, diameterKm: number, featureId: number, labelTier: MoonFeature['labelTier'], description: string): MoonFeature =>
  ({ id, name, lat, lon, diameterKm, kind: 'crater', labelTier, description, url: `https://planetarynames.wr.usgs.gov/Feature/${featureId}`, ...moonSource });
const mare = (id: string, name: string, lat: number, lon: number, diameterKm: number, labelTier: MoonFeature['labelTier'], description: string): MoonFeature =>
  ({ id: `mare-${id}`, name: `Mare ${name}`, lat, lon, diameterKm, kind: 'mare', labelTier, description, url: mareUrl, ...moonSource });

/** Default USGS control-network centers, east-positive. Diameters are catalog extents,
 * not crater diameters for maria. Terrain and relief remain a visual interpretation. */
export const moonFeatures: MoonFeature[] = [
  crater('tycho','Tycho',-43.30,-11.22,85.29,6163,0,'Güney yakın yüzdeki çarpma krateri. Çevresindeki ışınlar, yüzey yorumunda belirgin bir yön bulma işaretidir.'),
  crater('copernicus','Copernicus',9.62,-20.08,96.07,1296,0,'Mare Imbrium’un güneyindeki büyük çarpma krateri. Düzlükler ile kraterli yüksek alanlar arasındaki geçişte bulunur.'),
  crater('kepler','Kepler',8.12,-38.01,29.49,2990,2,'Batı yakın yüzde, Oceanus Procellarum bölgesindeki küçük çarpma krateri.'),
  crater('aristarchus','Aristarchus',23.73,-47.49,39.99,380,1,'Ay’ın kuzeybatı yakın yüzünde, Oceanus Procellarum içindeki adlandırılmış çarpma krateri.'),
  crater('plato','Plato',51.62,-9.38,100.68,4757,0,'Kuzey yakın yüzde, Mare Imbrium ile Mare Frigoris arasındaki krater.'),
  crater('clavius','Clavius',-58.62,-14.73,230.77,1236,1,'Güney yüksek alanlarındaki geniş çarpma krateri. Tycho’nun daha güneyinde yer alır.'),
  crater('grimaldi','Grimaldi',-5.38,-68.36,173.49,2252,1,'Yakın yüzün batı kenarına yakın, ekvatorun hemen güneyindeki geniş krater.'),
  crater('langrenus','Langrenus',-8.86,61.04,131.98,3273,1,'Mare Fecunditatis’in doğu kenarı yakınındaki geniş çarpma krateri.'),
  crater('eratosthenes','Eratosthenes',14.47,-11.32,58.77,1820,2,'Copernicus’un kuzeydoğusunda, Mare Imbrium’un güney kıyısındaki çarpma krateri.'),
  mare('imbrium','Imbrium',34.72,-14.91,1145.53,0,'Yağmurlar Denizi. Kuzeybatı yakın yüzde geniş, koyu renkli bir bazalt düzlüğü.'),
  mare('tranquillitatis','Tranquillitatis',8.35,30.83,875.75,0,'Sükûnet Denizi. Ekvatorun kuzeydoğusunda yer alan koyu renkli lav düzlükleri.'),
  mare('serenitatis','Serenitatis',27.29,18.36,674.28,1,'Dinginlik Denizi. Tranquillitatis’in kuzeyindeki geniş mare bölgesi.'),
  { id:'oceanus-procellarum',name:'Oceanus Procellarum',lat:20.67,lon:-56.68,diameterKm:2592.24,kind:'oceanus',labelTier:0,description:'Fırtınalar Okyanusu. Batı yakın yüz boyunca uzanan geniş lav düzlükleri; adı sıvı su bulunduğu anlamına gelmez.',url:'https://planetarynames.wr.usgs.gov/Feature/4395',...moonSource },
  mare('crisium','Crisium',16.18,59.10,555.92,0,'Bunalımlar Denizi. Doğu yakın yüzde, diğer büyük denizlerden ayrık görünen mare bölgesi.'),
  mare('fecunditatis','Fecunditatis',-7.83,53.67,840.35,1,'Bereket Denizi. Doğu yakın yüzde, ekvatorun güneyine uzanan koyu düzlük.'),
  mare('frigoris','Frigoris',57.59,-.01,1446.41,1,'Soğukluk Denizi. Kuzey yakın yüz boyunca uzanan uzun mare bölgesi.'),
  mare('humorum','Humorum',-24.48,-38.57,419.67,1,'Nem Denizi. Güneybatı yakın yüzdeki koyu renkli mare alanı.'),
  mare('nectaris','Nectaris',-15.19,34.60,339.39,1,'Nektar Denizi. Tranquillitatis’in güneyinde bulunan daha küçük mare alanı.'),
  mare('nubium','Nubium',-20.59,-17.29,714.50,1,'Bulutlar Denizi. Güney yakın yüzde, Tycho’nun kuzeyinde bulunan lav düzlüğü.'),
  mare('orientale','Orientale',-19.87,-94.67,294.16,1,'Doğu Denizi. Batı kenarın ötesindeki mare; değer tüm çevre havzanın değil, adlandırılmış düzlüğün boyutudur.'),
  mare('vaporum','Vaporum',13.20,4.09,242.46,2,'Buharlar Denizi. Yakın yüzün merkezine yakın, kuzey yarımküredeki küçük mare alanı.'),
  mare('cognitum','Cognitum',-10.53,-22.31,350.01,2,'Bilinen Deniz. Ekvatorun güneybatısındaki mare; IAU adı 1964 yılında kabul edilmiştir.'),
  mare('insularum','Insularum',7.79,-30.64,511.93,2,'Adalar Denizi. Copernicus ile Kepler çevresinde, batı yakın yüzdeki mare alanı.'),
  mare('anguis','Anguis',22.43,67.58,145.99,2,'Yılan Denizi. Mare Crisium’un kuzeydoğusundaki küçük mare alanı.'),
  mare('australe','Australe',-47.77,91.99,996.84,2,'Güney Denizi. Ay’ın güneydoğu kenarı boyunca uzanan mare alanı.'),
  mare('humboldtianum','Humboldtianum',56.92,81.54,230.78,2,'Kuzeydoğu kenarındaki mare. Alexander von Humboldt’un adını taşır.'),
  mare('ingenii','Ingenii',-33.25,164.83,282.20,1,'Zekâ Denizi. Ay’ın uzak yüzünde, güney yarımkürede bulunan mare alanı.'),
  mare('marginis','Marginis',12.70,86.52,357.63,2,'Kenar Denizi. Ay’ın doğu kenarına yakın, ekvatorun kuzeyindeki mare.'),
  mare('moscoviense','Moscoviense',27.28,148.12,275.57,1,'Moskova Denizi. Ay’ın uzak yüzünün kuzey yarımküresindeki mare alanı.'),
  mare('smythii','Smythii',-1.71,87.05,373.97,2,'Doğu kenarı yakınında, ekvator üzerinde yer alan mare; William Henry Smyth’in adını taşır.'),
  mare('spumans','Spumans',1.30,65.30,143.13,2,'Köpüren Deniz. Doğu yakın yüzde, ekvator yakınındaki küçük mare alanı.'),
  mare('undarum','Undarum',7.49,68.66,244.84,2,'Dalgalar Denizi. Doğu yakın yüzde Mare Crisium’un güneyindeki mare alanı.'),
];

export function getMoonLabelCandidates(cameraDistance: number, selectedFeature?: string): MoonFeature[] {
  const distance = Number.isFinite(cameraDistance) ? cameraDistance : 8;
  const tier = distance < 5 ? 2 : distance < 6.6 ? 1 : 0;
  return moonFeatures.filter(feature => feature.labelTier <= tier || feature.id === selectedFeature);
}

/** Verified NASA static reference values, not solar observations or live space weather. */
export const sunData = {
  id: 'sun', name: 'Güneş', starType: 'G2 V', status: 'authoritative_static' as const,
  radiusKm: 695_700, diameterKm: 1_391_400, massKg: 1.9884e30, ageBillionYears: 4.6,
  effectiveTemperatureK: 5772, coreTemperatureK: 15_710_000, meanEarthDistanceKm: 149_600_000,
  lightTravelSeconds: 149_600_000 / 299_792.458,
  source: 'NASA · Sun Fact Sheet', url: 'https://nssdc.gsfc.nasa.gov/planetary/factsheet/sunfact.html',
  structureUrl: 'https://science.nasa.gov/sun/facts/', accessed: '2026-09-16',
  layers: [
    {id:'photosphere',name:'Fotosfer',scale:'≈ 500 km',detail:'Gördüğümüz ışığın çıktığı katman. Etkin sıcaklık 5.772 K; katı bir yüzey değildir.'},
    {id:'chromosphere',name:'Kromosfer',scale:'≈ 2.500 km',detail:'Fotosferin üzerindeki ince atmosfer katmanı. Üst sınırında sıcaklık yaklaşık 30.000 K’ye ulaşır.'},
    {id:'corona',name:'Korona',scale:'Dış atmosfer',detail:'Çok seyrek dış atmosfer. Sıcaklığı 2 milyon °C’ye ulaşabilir; dışarı taşan madde güneş rüzgârına katılır.'},
  ],
};

/** Shared scene convention: +X=0° longitude, +Y=north, -Z=90° east. */
export function latLonToVector(lat: number, lon: number, radius = 2): [number, number, number] {
  const phi = lat * Math.PI / 180;
  const theta = lon * Math.PI / 180;
  return [radius * Math.cos(phi) * Math.cos(theta), radius * Math.sin(phi), -radius * Math.cos(phi) * Math.sin(theta)];
}

/** Geographic texture UVs. u increases eastwards; v increases northwards. */
export function latLonToUv(lat: number, lon: number): [number, number] {
  return [(lon + 180) / 360, (lat + 90) / 180];
}
