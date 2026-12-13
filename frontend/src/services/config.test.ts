import { describe, expect, it } from 'vitest';
import { DEFAULT_API_BASE_URL, resolveApiBase } from './config';

describe('resolveApiBase', () => {
  const httpLocation = { origin: 'http://192.168.1.5:8790', protocol: 'http:' };

  it('prefers the explicit env override', () => {
    expect(resolveApiBase('http://localhost:9999/api', httpLocation, '/api')).toBe(
      'http://localhost:9999/api',
    );
  });

  it('resolves same-origin from the web-mode meta marker', () => {
    expect(resolveApiBase(undefined, httpLocation, '/api')).toBe('http://192.168.1.5:8790/api');
  });

  it('uses an absolute meta value as-is', () => {
    expect(resolveApiBase(undefined, httpLocation, 'http://127.0.0.1:8790/api')).toBe(
      'http://127.0.0.1:8790/api',
    );
  });

  it('falls back to the local default without a marker (Vite/Electron)', () => {
    expect(resolveApiBase(undefined, httpLocation, null)).toBe(DEFAULT_API_BASE_URL);
    expect(resolveApiBase(undefined, { origin: 'null', protocol: 'file:' }, '/api')).toBe(
      DEFAULT_API_BASE_URL,
    );
    expect(resolveApiBase(undefined, undefined, null)).toBe(DEFAULT_API_BASE_URL);
  });
});
