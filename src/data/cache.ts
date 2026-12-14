/** Session memory only. No IP addresses or other diagnostics are persisted. */
export class MemoryCache<T> {
  private entries = new Map<string, { value: T; storedAt: number }>();
  get(key: string, maxAgeMs: number, now = Date.now()): T | null {
    const entry = this.entries.get(key);
    if (!entry || now < entry.storedAt || now - entry.storedAt > maxAgeMs) return null;
    return entry.value;
  }
  set(key: string, value: T, now = Date.now()): void {
    this.entries.set(key, { value, storedAt: now });
    if (this.entries.size > 32) this.entries.delete(this.entries.keys().next().value!);
  }
  clear(): void { this.entries.clear(); }
}

interface FetchOptions { timeoutMs?: number; maxBytes?: number; signal?:AbortSignal }

/** Read a bounded body, with an abort covering headers AND the streamed response. */
export async function fetchTextBounded(url: string, { timeoutMs = 7_000, maxBytes = 64_000, signal }: FetchOptions = {}): Promise<string> {
  const controller = new AbortController();
  if(signal?.aborted)throw new DOMException('Aborted','AbortError');
  const abort=()=>controller.abort();
  signal?.addEventListener('abort',abort,{once:true});
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, { signal: controller.signal, credentials: 'omit', referrerPolicy: 'no-referrer', cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const declared = Number(response.headers.get('content-length'));
    if (declared > maxBytes) throw new Error('Yanıt boyut sınırını aşıyor.');
    if (!response.body) return '';
    const reader = response.body.getReader();
    const chunks: Uint8Array[] = [];
    let size = 0;
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        size += value.byteLength;
        if (size > maxBytes) { await reader.cancel(); throw new Error('Yanıt boyut sınırını aşıyor.'); }
        chunks.push(value);
      }
    } finally { reader.releaseLock(); }
    const output = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) { output.set(chunk, offset); offset += chunk.length; }
    return new TextDecoder().decode(output);
  } finally { clearTimeout(timeout); signal?.removeEventListener('abort',abort); }
}
