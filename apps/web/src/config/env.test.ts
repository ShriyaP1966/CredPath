import { describe, expect, it } from 'vitest';
import { apiUrl, resolveApiBaseUrl } from './env';

const ORIGIN = 'http://localhost:4173';

describe('resolveApiBaseUrl', () => {
  it('falls back to same-origin when the variable is absent or blank', () => {
    expect(resolveApiBaseUrl(undefined, ORIGIN)).toBe('');
    expect(resolveApiBaseUrl('', ORIGIN)).toBe('');
    expect(resolveApiBaseUrl('   ', ORIGIN)).toBe('');
  });

  it('keeps an absolute http(s) origin and strips trailing slashes', () => {
    expect(resolveApiBaseUrl('http://localhost:8000', ORIGIN)).toBe('http://localhost:8000');
    expect(resolveApiBaseUrl('http://localhost:8000/', ORIGIN)).toBe('http://localhost:8000');
    expect(resolveApiBaseUrl('https://api.example.test/v1/', ORIGIN)).toBe(
      'https://api.example.test/v1',
    );
  });

  it('resolves a relative base against the current origin', () => {
    expect(resolveApiBaseUrl('/api', ORIGIN)).toBe(`${ORIGIN}/api`);
  });

  it('rejects unsupported protocols and malformed values', () => {
    expect(resolveApiBaseUrl('javascript:alert(1)', ORIGIN)).toBe('');
    expect(resolveApiBaseUrl('ftp://example.test', ORIGIN)).toBe('');
    expect(resolveApiBaseUrl('https://[bad', ORIGIN)).toBe('');
  });
});

describe('apiUrl', () => {
  it('always produces an absolute path under the configured base', () => {
    expect(apiUrl('/healthz')).toMatch(/\/healthz$/);
    expect(apiUrl('healthz')).toMatch(/\/healthz$/);
  });
});
