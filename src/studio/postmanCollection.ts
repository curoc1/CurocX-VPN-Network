export type Field = { name: string; value: string };
export type Draft = {
  protocol: 'HTTP' | 'GraphQL'; method: string; url: string; name: string;
  params: Field[]; headers: Field[]; bodyMode: 'none' | 'json' | 'text';
  body: string; query: string; variables: string;
};

export const verbs = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'];
export const postmanLimit = 2 * 1024 * 1024;
const requestLimit = 300;
const schema = 'https://schema.getpostman.com/json/collection/v2.1.0/collection.json';
export const sensitiveName = /authorization|authenticate|authentication|cookie|secret|password|passwd|passphrase|token|(?:api|private|access)[-_ ]?key|credential|session|signature|bearer|(?:^|[-_])(?:key|auth|csrf|jwt)(?:$|[-_])/i;
const supportedMime = new Set(['application/json', 'application/graphql', 'application/xml', 'application/graphql-response+json', 'text/plain', 'text/html', 'text/xml', '*/*']);

export const emptyDraft = (): Draft => ({
  protocol: 'HTTP', method: 'GET', url: '', name: '', params: [], headers: [],
  bodyMode: 'none', body: '', query: '', variables: '',
});

const record = (value: unknown) =>
  value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null;
const text = (value: unknown) => typeof value === 'string' ? value : '';
const list = (value: unknown) => Array.isArray(value) ? value as unknown[] : [];
const placeholder = /^\{\{[a-z\d_.-]+\}\}/i;
function requestName(name: string, fallback: string) {
  const clean = name.trim().slice(0, 150);
  return clean && !/https?:\/\/|(?:Bearer|Basic)\s+\S+|(?:token|secret|password|api[-_ ]?key)\s*[=:]\s*\S+/i.test(clean)
    ? clean : fallback;
}

function cleanAddress(value: string) {
  const clean = value.trim();
  const baseVariable = clean.match(placeholder)?.[0];
  const parsed = new URL(baseVariable ? `https://studio-placeholder.invalid${clean.slice(baseVariable.length)}` : clean);
  if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error('HTTP veya HTTPS adresi gerekli.');
  const params = [...parsed.searchParams.keys()].map((name) => ({ name, value: '' }));
  parsed.username = '';
  parsed.password = '';
  parsed.search = '';
  parsed.hash = '';
  let redactNext = false;
  parsed.pathname = parsed.pathname.split('/').map((part) => {
    let name = part;
    try { name = decodeURIComponent(part); } catch { /* Leave an invalid escape for manual review. */ }
    if (!name) return '';
    const redact = redactNext || name.length > 40 || /^(?:eyJ[A-Za-z\d_-]+\.|(?:Basic|Bearer)\s+)/i.test(name)
      || name.includes('=') || name.includes('@');
    redactNext = sensitiveName.test(name) || /^(?:reset|verify|invite|activate|confirm)$/i.test(name);
    return redact ? '{{deger}}' : part;
  }).join('/');
  let address = baseVariable
    ? `${baseVariable}${parsed.pathname === '/' ? '' : parsed.pathname}`
    : parsed.href;
  address = address.replace(/%7B%7B([a-z\d_.-]+)%7D%7D/gi, '{{$1}}');
  return { url: address, params };
}

function postmanAddress(value: unknown): { raw: string; params: Field[] | null } {
  if (typeof value === 'string') return { raw: value, params: null };
  const entry = record(value);
  if (!entry) return { raw: '', params: null };
  const host = Array.isArray(entry.host) ? list(entry.host).map(text).join('.') : text(entry.host);
  const path = Array.isArray(entry.path) ? list(entry.path).map(text).join('/') : text(entry.path);
  const port = text(entry.port);
  const raw = text(entry.raw) || (host ? `${text(entry.protocol) || 'https'}://${host}${port ? ':' + port : ''}${path ? '/' + path : ''}` : '');
  return { raw, params: Array.isArray(entry.query) ? fields(entry.query) : null };
}

function fields(value: unknown): Field[] {
  return list(value).flatMap((raw) => {
    const field = record(raw);
    const name = text(field?.key).trim();
    return name && field?.disabled !== true ? [{ name, value: text(field?.value) }] : [];
  });
}

function cleanHeaders(headers: Field[]) {
  return headers.flatMap(({ name, value }) => {
    const key = name.trim();
    if (!/^[!#$%&'*+.^_`|~0-9A-Za-z-]+$/.test(key) || sensitiveName.test(key)) return [];
    const lower = key.toLowerCase();
    const media = value.toLowerCase().split(';', 1)[0].trim();
    if ((lower === 'content-type' || lower === 'accept') && supportedMime.has(media)) return [{ name: key, value: media }];
    return [{ name: key, value: '' }];
  });
}

function cleanParams(params: Field[]) {
  return params.flatMap(({ name }) => name.trim() && !sensitiveName.test(name) ? [{ name: name.trim(), value: '' }] : []);
}

function jsonStructure(value: unknown, depth = 0): unknown {
  if (depth >= 18) return null;
  if (Array.isArray(value)) return value.slice(0, 100).map((child) => jsonStructure(child, depth + 1));
  const object = record(value);
  if (!object) return null;
  return Object.fromEntries(Object.entries(object).filter(([key]) => !sensitiveName.test(key))
    .map(([key, child]) => [key, jsonStructure(child, depth + 1)]));
}

function cleanQuery(query: string) {
  // Tokenize before removing string and number values. An invalid token omits the query.
  const tokenizer = /[\s,]+|#[^\r\n]*|"""(?:\\.|(?!"{3})[\s\S])*"""|"(?:\\.|[^"\\\r\n])*"|[_A-Za-z][_0-9A-Za-z]*|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\.{3}|[!$&():=@\[\]{|}]/gy;
  const clean: string[] = [];
  let offset = 0;
  while (offset < query.length) {
    const token = tokenizer.exec(query)?.[0];
    if (!token) return '';
    offset = tokenizer.lastIndex;
    if (token[0] !== '#') clean.push(token[0] === '"' ? '""' : /^-?\d/.test(token) ? '0' : token);
  }
  return clean.join('').trim();
}

function json(value: string) {
  try { return JSON.parse(value) as unknown; } catch { return undefined; }
}

export function sanitizeDraft(draft: Draft): Draft {
  const address = cleanAddress(draft.url);
  const cleanBody = draft.bodyMode === 'json' ? json(draft.body) : undefined;
  const variables = record(json(draft.variables));
  return {
    ...draft,
    name: requestName(draft.name, draft.protocol === 'GraphQL' ? 'GraphQL isteği' : `${draft.method} isteği`),
    url: address.url, headers: cleanHeaders(draft.headers),
    params: cleanParams([...address.params, ...draft.params]),
    bodyMode: cleanBody === undefined ? 'none' : 'json',
    body: cleanBody === undefined ? '' : JSON.stringify(jsonStructure(cleanBody), null, 2),
    query: draft.protocol === 'GraphQL' ? cleanQuery(draft.query) : '',
    variables: draft.protocol === 'GraphQL' && variables ? JSON.stringify(jsonStructure(variables), null, 2) : '',
  };
}

function importedDraft(raw: unknown, name: string): Draft | null {
  const request = record(raw);
  if (!request && typeof raw !== 'string') return null;
  const method = typeof raw === 'string' ? 'GET' : (text(request?.method).toUpperCase() || 'GET');
  if (!verbs.includes(method)) return null;
  const address = postmanAddress(request?.url ?? raw);
  const headers = fields(request?.header);
  const body = record(request?.body);
  const rawBody = body?.mode === 'raw' && body.disabled !== true ? text(body.raw) : '';
  const rawJson = json(rawBody);
  const customGraphql = body?.mode === 'graphql' && body.disabled !== true ? record(body.graphql) : null;
  const payload = customGraphql ?? record(rawJson);
  const query = method === 'POST' ? text(payload?.query) : '';
  const variables = payload?.variables;
  const variablesText = typeof variables === 'string' ? variables : record(variables) ? JSON.stringify(variables) : '';
  if (!address.raw) return null;
  try {
    const draft = sanitizeDraft({
      ...emptyDraft(), protocol: query ? 'GraphQL' : 'HTTP', method, url: address.raw,
      name: requestName(name, `${method} isteği`), headers, query, variables: variablesText,
      bodyMode: rawJson === undefined || query ? 'none' : 'json', body: query ? '' : rawBody,
    });
    if (address.params) draft.params = cleanParams(address.params);
    return draft;
  } catch {
    return null;
  }
}

export function importPostman(source: string) {
  const tree = record(json(source.replace(/^\uFEFF/, '')));
  const info = record(tree?.info);
  if (!tree || !info || !/\/collection\/v2\.1\.0\/collection\.json$/i.test(text(info.schema)) || !Array.isArray(tree.item)) {
    throw new Error('Geçerli bir Postman v2.1 koleksiyonu seçin.');
  }
  const drafts: Draft[] = [];
  let visited = 0;
  let skipped = 0;
  function collect(items: unknown[], folders: string[], depth: number) {
    if (depth > 16) throw new Error('Koleksiyon 16 klasör düzeyinden daha derin.');
    for (const raw of items) {
      if (++visited > requestLimit) throw new Error('Koleksiyon 300 istek ve klasör sınırını aşıyor.');
      const item = record(raw);
      const name = requestName(text(item?.name), 'Adsız');
      if (item && Array.isArray(item.item)) {
        collect(item.item, [...folders, name], depth + 1);
      } else {
        const draft = importedDraft(item?.request, [...folders, name].join(' / '));
        if (draft) drafts.push(draft);
        else skipped++;
      }
    }
  }
  collect(tree.item, [], 0);
  return { name: requestName(text(info.name), 'Postman koleksiyonu'), drafts, skipped };
}

export function exportPostman(name: string, drafts: Draft[]) {
  const item = drafts.map((draft) => {
    const clean = sanitizeDraft(draft);
    const header = clean.headers.map(({ name: key, value }) => ({ key, value }));
    const graphql = clean.protocol === 'GraphQL';
    const raw = graphql ? JSON.stringify({ query: clean.query, variables: json(clean.variables) ?? {} }, null, 2) : clean.body;
    const method = graphql ? 'POST' : clean.method;
    const body = raw && method !== 'GET' && method !== 'HEAD'
      ? { mode: 'raw', raw, options: { raw: { language: 'json' } } } : undefined;
    if (body && !header.some(({ key }) => key.toLowerCase() === 'content-type')) header.push({ key: 'Content-Type', value: 'application/json' });
    const query = clean.params.map(({ name: key, value }) => ({ key, value }));
    const suffix = new URLSearchParams(query.map(({ key, value }) => [key, value])).toString();
    const url = suffix ? `${clean.url}?${suffix}` : clean.url;
    return { name: clean.name, request: { method, url, header, auth: { type: 'noauth' }, ...(body && { body }) } };
  });
  return JSON.stringify({ info: { name: requestName(name, 'API koleksiyonu'), schema }, item }, null, 2) + '\n';
}
