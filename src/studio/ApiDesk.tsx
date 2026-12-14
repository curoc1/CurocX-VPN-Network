import { useEffect, useMemo, useRef, useState } from 'react';
import { Braces, Code2, Download, Folder, Plus, Save, Send, Square, Upload, X } from 'lucide-react';
import { emptyDraft, exportPostman, importPostman, postmanLimit, sanitizeDraft, sensitiveName, verbs } from './postmanCollection';
import type { Draft, Field } from './postmanCollection';
import './ApiDesk.css';

type Saved = { id: number; draft: Draft };
type Collection = { id: number; name: string; requests: Saved[] };
type Reply = {
  status: number; statusText: string; ms: number; body: string; bytes: number;
  truncated: boolean; headers: [string, string][];
};
const responseLimit = 1024 * 1024;
const requestTimeout = 30_000;
let nextId = 1;
// Saved requests live only in this page's memory, including across module navigation.
let sessionCollections: Collection[] = [];

function parseJson(value: string, label: string) {
  try {
    return JSON.parse(value) as unknown;
  } catch {
    throw new Error(`${label} geçerli JSON olmalı.`);
  }
}

function buildRequest(draft: Draft): Request {
  if (/\{\{|%7b%7b/i.test(draft.url)) throw new Error('Adresteki değişkenleri gerçek değerleriyle değiştirin.');
  let destination: URL;
  try {
    destination = new URL(draft.url.trim());
  } catch {
    throw new Error('Tam bir HTTP veya HTTPS adresi girin.');
  }
  if (!['http:', 'https:'].includes(destination.protocol) || destination.username || destination.password) {
    throw new Error('HTTP veya HTTPS adresi girin. Kullanıcı adı ve parolayı URL’ye eklemeyin.');
  }
  for (const { name, value } of draft.params) {
    if (name.trim()) destination.searchParams.append(name.trim(), value);
  }

  const headers = new Headers();
  for (const { name, value } of draft.headers) {
    if (!name.trim()) continue;
    try {
      headers.append(name.trim(), value);
    } catch {
      throw new Error('Başlıklarda geçersiz ad veya değer var.');
    }
  }

  const method = draft.protocol === 'GraphQL' ? 'POST' : draft.method;
  const init: RequestInit = { method, headers, credentials: 'omit', mode: 'cors', redirect: 'manual' };
  if (draft.protocol === 'GraphQL') {
    if (!draft.query.trim()) throw new Error('GraphQL sorgusu girin.');
    const variables = draft.variables.trim() ? parseJson(draft.variables, 'Değişkenler') : {};
    if (!variables || typeof variables !== 'object' || Array.isArray(variables)) {
      throw new Error('GraphQL değişkenleri bir JSON nesnesi olmalı.');
    }
    init.body = JSON.stringify({ query: draft.query.trim(), variables });
    if (!headers.has('content-type')) headers.set('content-type', 'application/json');
  } else if (method !== 'GET' && method !== 'HEAD' && draft.bodyMode !== 'none') {
    if (draft.bodyMode === 'json') parseJson(draft.body, 'Gövde');
    init.body = draft.body;
    if (!headers.has('content-type')) {
      headers.set('content-type', draft.bodyMode === 'json' ? 'application/json' : 'text/plain; charset=utf-8');
    }
  }
  const request = new Request(destination, init);
  for (const [name] of headers) {
    if (!request.headers.has(name)) throw new Error(`Tarayıcı “${name}” başlığını göndermeye izin vermiyor.`);
  }
  return request;
}

async function readReply(response: Response, started: number): Promise<Reply> {
  const reader = response.body?.getReader();
  const charset = response.headers.get('content-type')?.match(/;\s*charset\s*=\s*["']?([^\s;"']+)/i)?.[1];
  let decoder: TextDecoder;
  try { decoder = new TextDecoder(charset); } catch { decoder = new TextDecoder(); }
  let body = '';
  let bytes = 0;
  let truncated = false;
  try {
    if (reader) {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        const remaining = responseLimit - bytes;
        const segment = value.subarray(0, remaining);
        body += decoder.decode(segment, { stream: true });
        bytes += segment.byteLength;
        if (value.byteLength > remaining) {
          truncated = true;
          void reader.cancel().catch(() => undefined);
          break;
        }
      }
    }
  } finally {
    reader?.releaseLock();
  }
  body += decoder.decode();
  const headers: [string, string][] = [];
  response.headers.forEach((value, name) => headers.push([name, value]));
  return {
    status: response.status, statusText: response.statusText, ms: Math.round(performance.now() - started),
    headers, body, bytes, truncated,
  };
}

function Fields({ title, rows, change }: { title: string; rows: Field[]; change: (rows: Field[]) => void }) {
  function edit(index: number, patch: Partial<Field>) {
    change(rows.map((row, position) => position === index ? { ...row, ...patch } : row));
  }

  return (
    <div className="api-desk__fields">
      {rows.map((row, index) => (
        <div className="api-desk__field" key={index}>
          <input aria-label={`${title} adı ${index + 1}`} placeholder="Ad" value={row.name} onChange={(event) => edit(index, { name: event.target.value })} />
          <input aria-label={`${title} değeri ${index + 1}`} placeholder="Değer" type={sensitiveName.test(row.name) ? 'password' : 'text'}
            autoComplete="off" value={row.value} onChange={(event) => edit(index, { value: event.target.value })} />
          <button type="button" className="api-desk__icon" aria-label={`${title} ${index + 1} sil`}
            onClick={() => change(rows.filter((_, position) => position !== index))}><X size={15} /></button>
        </div>
      ))}
      <button type="button" className="api-desk__small" onClick={() => change([...rows, { name: '', value: '' }])}><Plus size={15} />{title} ekle</button>
    </div>
  );
}

export default function ApiDesk() {
  const [draft, setDraft] = useState(emptyDraft);
  const [collections, setCollections] = useState(() => sessionCollections);
  const [collectionId, setCollectionId] = useState<number | null>(() => sessionCollections[0]?.id ?? null);
  const [savedId, setSavedId] = useState<number | null>(null);
  const [newCollection, setNewCollection] = useState('');
  const [section, setSection] = useState<'params' | 'headers' | 'body'>('params');
  const [replyTab, setReplyTab] = useState<'pretty' | 'raw' | 'headers'>('pretty');
  const [result, setResult] = useState<Reply | null>(null);
  const [error, setError] = useState('');
  const [saveMessage, setSaveMessage] = useState('');
  const [collectionMessage, setCollectionMessage] = useState('');
  const [collectionError, setCollectionError] = useState('');
  const [importing, setImporting] = useState(false);
  const [busy, setBusy] = useState(false);
  const active = useRef<AbortController | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const collection = collections.find(({ id }) => id === collectionId);
  const position = collection?.requests.findIndex(({ id }) => id === savedId) ?? -1;
  const bodyAllowed = draft.protocol === 'GraphQL' || (draft.method !== 'GET' && draft.method !== 'HEAD');

  useEffect(() => () => {
    const controller = active.current;
    active.current = null;
    controller?.abort();
  }, []);

  function update(patch: Partial<Draft>) {
    setDraft((current) => ({ ...current, ...patch }));
    setSaveMessage('');
  }

  function store(next: Collection[]) {
    sessionCollections = next;
    setCollections(next);
  }

  function addCollection() {
    const name = newCollection.trim();
    if (!name) return;
    const id = nextId++;
    store([...collections, { id, name, requests: [] }]);
    setCollectionId(id);
    setSavedId(null);
    setNewCollection('');
    setSaveMessage('');
  }

  function save() {
    if (!collection || !draft.url.trim()) return;
    let template: Draft;
    try { template = sanitizeDraft(draft); } catch {
      setSaveMessage('Kaydetmek için geçerli bir HTTP veya HTTPS adresi girin.');
      return;
    }
    const id = savedId ?? nextId++;
    const saved = { id, draft: template };
    store(collections.map((group) => group.id === collection.id
      ? { ...group, requests: savedId === null ? [...group.requests, saved] : group.requests.map((request) => request.id === id ? saved : request) }
      : group));
    setSavedId(id);
    setSaveMessage('İstek şablonu koleksiyona kaydedildi.');
  }

  async function importCollection(file: File) {
    setCollectionError('');
    setCollectionMessage('');
    if (file.size > postmanLimit) {
      setCollectionError('Koleksiyon dosyası en fazla 2 MiB olabilir.');
      return;
    }
    setImporting(true);
    try {
      const imported = importPostman(await file.text());
      const id = nextId++;
      const requests = imported.drafts.map((draft) => ({ id: nextId++, draft }));
      store([...sessionCollections, { id, name: imported.name, requests }]);
      setCollectionId(id);
      setSavedId(null);
      setCollectionMessage(`${requests.length} istek eklendi.${imported.skipped ? ` ${imported.skipped} istek atlandı.` : ''}`);
    } catch (issue) {
      setCollectionError(issue instanceof Error ? issue.message : 'Koleksiyon okunamadı.');
    } finally {
      setImporting(false);
    }
  }

  function downloadCollection() {
    if (!collection) return;
    setCollectionError('');
    const data = exportPostman(collection.name, collection.requests.map(({ draft }) => draft));
    const url = URL.createObjectURL(new Blob([data], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `${collection.name.replace(/[^\p{L}\p{N}\s_-]/gu, '-').trim() || 'api'}.postman_collection.json`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setCollectionMessage('Postman v2.1 şablonu indirildi.');
  }

  function openRequest(group: Collection, request: Saved) {
    setCollectionId(group.id);
    setSavedId(request.id);
    setDraft(request.draft);
    setSection(request.draft.protocol === 'GraphQL' ? 'body' : 'params');
    setSaveMessage('');
    setResult(null);
    setError('');
  }

  function clearDraft() {
    setDraft(emptyDraft());
    setSavedId(null);
    setSection('params');
    setSaveMessage('');
    setResult(null);
    setError('');
  }

  async function send() {
    if (active.current) return;
    setError('');
    setResult(null);
    let request: ReturnType<typeof buildRequest>;
    try {
      request = buildRequest(draft);
    } catch (issue) {
      setError((issue as Error).message);
      return;
    }

    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    const started = performance.now();
    const timeout = setTimeout(() => controller.abort('timeout'), requestTimeout);
    try {
      const response = await fetch(request, { signal: controller.signal });
      if (response.type === 'opaqueredirect') throw new Error('Sunucu yönlendirme döndürdü. Hedef adresi doğrudan girin.');
      const reply = await readReply(response, started);
      if (active.current === controller) setResult(reply);
    } catch (issue) {
      if (active.current !== controller) return;
      if (controller.signal.aborted) {
        setError(controller.signal.reason === 'timeout' ? 'İstek 30 saniyede tamamlanamadı.' : 'İstek iptal edildi.');
      } else {
        setError(issue instanceof TypeError
          ? 'Tarayıcı yanıtı alamadı. Adresi, bağlantıyı ve sunucunun CORS izinlerini denetleyin.'
          : (issue as Error).message);
      }
    } finally {
      clearTimeout(timeout);
      if (active.current === controller) {
        active.current = null;
        setBusy(false);
      }
    }
  }

  const pretty = useMemo(() => {
    if (!result?.body.trim() || result.truncated) return result?.body ?? '';
    try { return JSON.stringify(JSON.parse(result.body), null, 2); } catch { return result.body; }
  }, [result]);

  return (
    <section className="api-desk" aria-label="API Stüdyosu">
      <div role="complementary" aria-label="Koleksiyonlar" className="api-desk__collections">
        <h2><Folder size={17} /> Koleksiyonlar</h2>
        <form className="api-desk__collection-form" onSubmit={(event) => { event.preventDefault(); addCollection(); }}>
          <input aria-label="Koleksiyon adı" placeholder="Koleksiyon adı" value={newCollection} onChange={(event) => setNewCollection(event.target.value)} />
          <button className="api-desk__icon" aria-label="Koleksiyon oluştur" type="submit" disabled={!newCollection.trim()}><Plus size={16} /></button>
        </form>
        <div className="api-desk__collection-tools">
          <input ref={fileInput} type="file" accept=".json,application/json" hidden onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = '';
            if (file) void importCollection(file);
          }} />
          <button type="button" className="api-desk__small" aria-label="Postman koleksiyonu içe aktar"
            disabled={importing} onClick={() => fileInput.current?.click()}><Upload size={14} /> İçe aktar</button>
          <button type="button" className="api-desk__small" aria-label="Postman koleksiyonu dışa aktar"
            disabled={!collection} onClick={downloadCollection}><Download size={14} /> Dışa aktar</button>
        </div>
        <p>Şablonlar bu oturumda kalır. Kayıt ve aktarım sırasında istek değerleri temizlenir.</p>
        {collectionError && <p className="api-desk__error" role="alert">{collectionError}</p>}
        {collectionMessage && <p className="api-desk__save-message" role="status">{collectionMessage}</p>}
        <div className="api-desk__list">
          {collections.map((group) => (
            <div className="api-desk__group" key={group.id}>
              <button type="button" className="api-desk__group-name" aria-pressed={collectionId === group.id}
                onClick={() => {
                  if (group.id === collectionId) return;
                  setCollectionId(group.id);
                  setSavedId(null);
                  setSaveMessage('');
                }}>
                <Folder size={15} /><span>{group.name}</span><small>{group.requests.length}</small>
              </button>
              {collectionId === group.id && group.requests.map((request) => (
                <button type="button" key={request.id} className="api-desk__request" aria-pressed={request.id === savedId}
                  disabled={busy} onClick={() => openRequest(group, request)}>
                  <span>{request.draft.protocol === 'GraphQL' ? 'GQL' : request.draft.method}</span>{request.draft.name}
                </button>
              ))}
            </div>
          ))}
        </div>
      </div>

      <div className="api-desk__main">
        <div className="api-desk__heading">
          <div className="api-desk__title"><Code2 size={22} /><h1>API Stüdyosu</h1></div>
          <div className="api-desk__actions">
            <button type="button" className="api-desk__small" onClick={clearDraft} disabled={busy}><Plus size={15} /> Yeni istek</button>
            <button type="button" className="api-desk__small" onClick={save} disabled={!collection || !draft.url.trim()}>
              <Save size={15} /> Kaydet
            </button>
          </div>
        </div>

        <div className="api-desk__card">
          {collection && position >= 0 && collection.requests.length > 1 && <div className="api-desk__collection-step" role="group" aria-label="Koleksiyon sırası">
            <span>{position + 1} / {collection.requests.length}</span>
            <button type="button" className="api-desk__small" disabled={busy || position === 0}
              onClick={() => openRequest(collection, collection.requests[position - 1])}>Önceki</button>
            <button type="button" className="api-desk__small" disabled={busy || position === collection.requests.length - 1}
              onClick={() => openRequest(collection, collection.requests[position + 1])}>Sıradaki</button>
          </div>}
          <div className="api-desk__metadata">
            <input aria-label="İstek adı" placeholder="İstek adı" autoComplete="off" className="api-desk__request-name" value={draft.name}
              onChange={(event) => update({ name: event.target.value })} />
            <div role="group" aria-label="İstek protokolü" className="api-desk__tabs">
              {(['HTTP', 'GraphQL'] as const).map((protocol) => (
                <button key={protocol} type="button" aria-pressed={draft.protocol === protocol} onClick={() => {
                  update({ protocol });
                  setSection(protocol === 'GraphQL' ? 'body' : 'params');
                }}>{protocol === 'GraphQL' && <Braces size={14} />}{protocol}</button>
              ))}
            </div>
          </div>
          <form className="api-desk__address" onSubmit={(event) => { event.preventDefault(); void send(); }}>
            <select aria-label="HTTP yöntemi" value={draft.protocol === 'GraphQL' ? 'POST' : draft.method}
              disabled={draft.protocol === 'GraphQL'} onChange={(event) => update({ method: event.target.value })}>
              {verbs.map((method) => <option key={method}>{method}</option>)}
            </select>
            <input aria-label="İstek adresi" autoComplete="off" spellCheck={false} inputMode="url" placeholder="https://api.example.com" value={draft.url}
              onChange={(event) => update({ url: event.target.value })} />
            {busy
              ? <button className="api-desk__send" type="button" onClick={() => active.current?.abort()}><Square size={15} /> Durdur</button>
              : <button className="api-desk__send" type="submit"><Send size={15} /> Gönder</button>}
          </form>
          <div className="api-desk__tabs api-desk__request-tabs" role="group" aria-label="İstek ayrıntıları">
            <button type="button" aria-pressed={section === 'params'} onClick={() => setSection('params')}>Parametreler</button>
            <button type="button" aria-pressed={section === 'headers'} onClick={() => setSection('headers')}>Başlıklar</button>
            <button type="button" aria-pressed={section === 'body'} onClick={() => setSection('body')}>{draft.protocol === 'GraphQL' ? 'Sorgu' : 'Gövde'}</button>
          </div>
          {section === 'params' && <Fields title="Parametre" rows={draft.params} change={(params) => update({ params })} />}
          {section === 'headers' && <Fields title="Başlık" rows={draft.headers} change={(headers) => update({ headers })} />}
          {section === 'body' && (draft.protocol === 'GraphQL' ? (
            <div className="api-desk__body api-desk__body--graphql">
              <label>Sorgu<textarea spellCheck={false} value={draft.query} onChange={(event) => update({ query: event.target.value })} /></label>
              <label>Değişkenler (JSON)<textarea spellCheck={false} placeholder="{}" value={draft.variables}
                onChange={(event) => update({ variables: event.target.value })} /></label>
            </div>
          ) : !bodyAllowed ? <p>Bu HTTP yöntemi gövde göndermez.</p> : (
            <div className="api-desk__body">
              <select aria-label="Gövde biçimi" value={draft.bodyMode} onChange={(event) => update({ bodyMode: event.target.value as Draft['bodyMode'] })}>
                <option value="none">Gövde yok</option><option value="json">JSON</option><option value="text">Düz metin</option>
              </select>
              {draft.bodyMode !== 'none' && <textarea aria-label="İstek gövdesi" spellCheck={false} value={draft.body}
                onChange={(event) => update({ body: event.target.value })} />}
            </div>
          ))}
          {saveMessage && <p className="api-desk__save-message" role="status">{saveMessage}</p>}
        </div>

        <div className="api-desk__card api-desk__response" aria-busy={busy}>
          <div className="api-desk__response-heading">
            <h2>Yanıt</h2>
            {result && <div className="api-desk__stats" role="status">
              <strong className={result.status >= 400 ? 'api-desk__bad' : ''}>{result.status} {result.statusText}</strong>
              <span>{result.ms.toLocaleString('tr-TR')} ms</span><span>{result.bytes.toLocaleString('tr-TR')} B{result.truncated ? '+' : ''}</span>
            </div>}
          </div>
          {error && <p className="api-desk__error" role="alert">{error}</p>}
          {!error && busy && <p role="status">Yanıt bekleniyor…</p>}
          {!result && !busy && !error && <p>Yanıt görmek için bir istek gönderin.</p>}
          {result && <>
            <div className="api-desk__tabs" role="group" aria-label="Yanıt görünümü">
              <button type="button" aria-pressed={replyTab === 'pretty'} onClick={() => setReplyTab('pretty')}>Biçimli</button>
              <button type="button" aria-pressed={replyTab === 'raw'} onClick={() => setReplyTab('raw')}>Ham</button>
              <button type="button" aria-pressed={replyTab === 'headers'} onClick={() => setReplyTab('headers')}>Yanıt başlıkları</button>
            </div>
            {replyTab === 'headers'
              ? result.headers.length ? <dl>{result.headers.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl> : <p>Görüntülenebilir yanıt başlığı yok.</p>
              : <pre>{(replyTab === 'pretty' ? pretty : result.body) || 'Yanıt gövdesi boş.'}</pre>}
            {result.truncated && <p>Yanıtın ilk 1 MiB bölümü gösteriliyor.</p>}
          </>}
        </div>
      </div>
    </section>
  );
}
