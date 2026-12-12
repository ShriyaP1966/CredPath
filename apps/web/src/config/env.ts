/**
 * API base URL resolution.
 *
 * VITE_API_BASE_URL is optional. When it is absent, blank, malformed, or not
 * http(s), we fall back to the empty string, i.e. same-origin requests. That is
 * the `make demo` contract: FastAPI serves the built UI and the API together,
 * so the browser must not need a separate host or port.
 */

const SAME_ORIGIN = '';
const ALLOWED_PROTOCOLS = new Set(['http:', 'https:']);

export function resolveApiBaseUrl(rawValue: string | undefined, origin: string): string {
  const value = rawValue?.trim();
  if (!value) {
    return SAME_ORIGIN;
  }

  try {
    const parsed = new URL(value, origin);
    if (!ALLOWED_PROTOCOLS.has(parsed.protocol)) {
      return SAME_ORIGIN;
    }
    const path = parsed.pathname === '/' ? '' : parsed.pathname.replace(/\/+$/, '');
    return `${parsed.origin}${path}`;
  } catch {
    return SAME_ORIGIN;
  }
}

function currentOrigin(): string {
  return typeof window === 'undefined' ? 'http://localhost' : window.location.origin;
}

export const apiBaseUrl = resolveApiBaseUrl(import.meta.env.VITE_API_BASE_URL, currentOrigin());

/** Build an absolute URL for an API path, honouring the configured base. */
export function apiUrl(path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${apiBaseUrl}${normalizedPath}`;
}
