/**
 * API location configuration. The backend is always a local service —
 * never point this at a remote host (docs/architecture.md §23).
 *
 * Resolution order:
 *  1. Explicit VITE_API_BASE_URL build-time override.
 *  2. Web mode: when the backend serves this UI it injects
 *     <meta name="longvid-api-base" content="/api"> — resolve same-origin
 *     (or the absolute content value) so any port/host works.
 *  3. Default local backend at 127.0.0.1:8790 (Vite dev + packaged Electron).
 */

export const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8790/api';

export interface LocationLike {
  origin: string;
  protocol: string;
}

export function resolveApiBase(
  envBase: string | undefined,
  locationLike: LocationLike | undefined,
  metaBase: string | null,
): string {
  if (envBase) return envBase;
  if (metaBase && locationLike && locationLike.protocol.startsWith('http')) {
    return metaBase.startsWith('http') ? metaBase : `${locationLike.origin}${metaBase}`;
  }
  return DEFAULT_API_BASE_URL;
}

function detectMetaBase(): string | null {
  if (typeof document === 'undefined') return null;
  return document.querySelector('meta[name="longvid-api-base"]')?.getAttribute('content') ?? null;
}

export const API_BASE_URL: string = resolveApiBase(
  import.meta.env.VITE_API_BASE_URL,
  typeof window !== 'undefined' ? window.location : undefined,
  detectMetaBase(),
);

/** Origin portion used to build asset URLs from backend-relative paths. */
export const API_ORIGIN = API_BASE_URL.replace(/\/api\/?$/, '');
