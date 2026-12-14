import { describe, expect, it, vi } from 'vitest';
import { emptyDraft, exportPostman, importPostman, sanitizeDraft } from './postmanCollection';

const schema = 'https://schema.getpostman.com/json/collection/v2.1.0/collection.json';
const collection = (item: unknown[]) => JSON.stringify({
  info: { name: 'Ürün API', schema },
  auth: { type: 'bearer', bearer: [{ key: 'token', value: 'collection-secret' }] },
  variable: [{ key: 'baseUrl', value: 'environment-secret' }],
  event: [{ listen: 'prerequest', script: { exec: ['fetch("import-must-not-run")'] } }],
  item,
});

describe('Postman v2.1 collection transfer', () => {
  it('flattens folders and drops credentials, scripts, cookies and input values', () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    try {
      const result = importPostman(collection([{ name: 'Ürünler', item: [
        { name: 'Yaz', request: {
          method: 'PUT',
          url: 'https://user:url-secret@example.test/api/items?limit=2&limit=3&token=url-token#personal',
          auth: { type: 'apikey', apikey: [{ key: 'value', value: 'request-secret' }] },
          header: [
            { key: 'Authorization', value: 'Bearer header-secret' },
            { key: 'X-Api-Key', value: 'api-secret' },
            { key: 'Cookie', value: 'browser-secret' },
            { key: 'Content-Type', value: 'application/json; charset=utf-8' },
            { key: 'X-Client', value: 'custom-secret' },
            { key: 'X-Disabled', value: 'skip', disabled: true },
          ],
          body: { mode: 'raw', raw: '{"password":"body-secret","note":"opaque-secret","items":[{"ok":true,"session":"nested-secret"}]}' },
        }, response: [{ body: 'response-secret' }] },
      ] }]));
      expect(result.name).toBe('Ürün API');
      expect(result.drafts[0]).toMatchObject({
        name: 'Ürünler / Yaz', url: 'https://example.test/api/items', method: 'PUT',
        params: [{ name: 'limit', value: '' }, { name: 'limit', value: '' }],
        headers: [{ name: 'Content-Type', value: 'application/json' }, { name: 'X-Client', value: '' }],
      });
      expect(JSON.parse(result.drafts[0].body)).toEqual({ note: null, items: [{ ok: null }] });
      expect(JSON.stringify(result)).not.toMatch(/secret|url-token|personal/);
      expect(fetch).not.toHaveBeenCalled();
    } finally { vi.unstubAllGlobals(); }
  });

  it('keeps GraphQL structure while clearing comments and inline values across a round trip', () => {
    const input = collection([{ name: 'GraphQL', request: {
      method: 'POST',
      url: { raw: '{{baseUrl}}/graphql?disabled=skip', query: [{ key: 'page', value: '1' }, { key: 'disabled', value: '2', disabled: true }] },
      body: { mode: 'graphql', graphql: {
        query: 'query Read($id: ID!) { user(id: $id, note: "literal-secret", count: 772) { id } } # comment-secret',
        variables: '{"id":"variable-secret","apiKey":"key-secret"}',
      } },
    } }]);
    const imported = importPostman(input);
    expect(imported.drafts[0]).toMatchObject({
      protocol: 'GraphQL', url: '{{baseUrl}}/graphql', params: [{ name: 'page', value: '' }],
      query: 'query Read($id: ID!) { user(id: $id, note: "", count: 0) { id } }',
    });
    const output = exportPostman(imported.name, imported.drafts);
    expect(output).not.toMatch(/secret|772|disabled/);
    const parsed = JSON.parse(output);
    expect(parsed.info.schema).toBe(schema);
    expect(parsed.item[0].request.auth).toEqual({ type: 'noauth' });
    expect(parsed.item[0].request.url).toBe('{{baseUrl}}/graphql?page=');
    expect(importPostman(output).drafts[0]).toMatchObject({
      protocol: 'GraphQL', variables: JSON.stringify({ id: null }, null, 2),
    });
  });

  it('skips unsupported requests and clears credential paths and opaque bodies', () => {
    const result = importPostman(collection([
      { name: 'Unsupported', request: { method: 'TRACE', url: 'https://example.test' } },
      { name: 'Other scheme', request: 'file:///local' },
      { name: 'Post', request: { method: 'POST', url: 'https://example.test/reset/path-secret', body: { mode: 'raw', raw: 'body-secret' } } },
    ]));
    expect(result.skipped).toBe(2);
    expect(result.drafts[0]).toMatchObject({ url: 'https://example.test/reset/{{deger}}', body: '', bodyMode: 'none' });
    expect(sanitizeDraft(result.drafts[0])).toEqual(result.drafts[0]);
  });

  it('rejects unknown schemas and excessive item counts before any requests are imported', () => {
    expect(() => importPostman('{"info":{"schema":"https://example.test/unknown"},"item":[]}')).toThrow('Postman v2.1');
    expect(() => importPostman(collection(Array.from({ length: 301 }, () => ({ request: 'https://example.test' }))))).toThrow('300');
  });

  it('sanitizes a manually saved draft and leaves the working copy untouched', () => {
    const draft = { ...emptyDraft(), url: 'https://example.test/?api_key=abc', headers: [{ name: 'X-Any', value: 'xyz' }] };
    expect(sanitizeDraft(draft)).toMatchObject({ url: 'https://example.test/', params: [], headers: [{ name: 'X-Any', value: '' }] });
    expect(draft.headers[0].value).toBe('xyz');
  });

  it('rejects malformed GraphQL literals without preserving their contents', () => {
    const draft = { ...emptyDraft(), protocol: 'GraphQL' as const, url: 'https://example.test/gql',
      name: 'Bearer credential-secret', query: '{ viewer(name:"unclosed-secret) { id } }' };
    expect(sanitizeDraft(draft)).toMatchObject({ name: 'GraphQL isteği', query: '' });
  });
});
