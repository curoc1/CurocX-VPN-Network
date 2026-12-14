import countrySource from '../../public/data/countries-info.json';

export interface Country {
  id: string;
  name: string;
  capital?: string;
  population?: number;
  populationYear?: number;
  areaKm2?: number;
  lat: number;
  lon: number;
  source?: string;
  url?: string;
}

const countries = countrySource as Country[];
const byId = new Map(countries.map(country => [country.id, country]));

export function getCountries(): Country[] { return countries; }
export function getCountry(id: string): Country | undefined { return byId.get(id); }
