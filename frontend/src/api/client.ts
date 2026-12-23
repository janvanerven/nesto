export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}

let getToken: (() => string | undefined) | null = null
let refreshToken: (() => Promise<string | undefined>) | null = null
let refreshInFlight: Promise<string | undefined> | null = null
let onSessionExpired: (() => void) | null = null

export function setTokenGetter(getter: () => string | undefined) {
  getToken = getter
}

export function setTokenRefresher(refresher: () => Promise<string | undefined>) {
  refreshToken = refresher
}

export function setSessionExpiredHandler(handler: () => void) {
  onSessionExpired = handler
}

// Cache the discovered OIDC key so we avoid iterating all localStorage keys
// on every apiFetch call. The key format is `oidc.user:{authority}:{client_id}`
// and is stable for the lifetime of a session.
let cachedOidcKey: string | null = null

// Read user data directly from OIDC localStorage (source of truth,
// always fresher than the React state closure)
function getStoredOidcUser(): { access_token?: string; expires_at?: number } | null {
  // Fast path: reuse the cached key
  if (cachedOidcKey) {
    const item = localStorage.getItem(cachedOidcKey)
    if (item) {
      try {
        return JSON.parse(item)
      } catch {
        cachedOidcKey = null
      }
    } else {
      // Key was removed (sign-out); clear the cache
      cachedOidcKey = null
    }
  }

  // Slow path: scan once to find the key, then cache it
  for (let i = 0; i < localStorage.length; i++) {
    const key = localStorage.key(i)
    if (key?.startsWith('oidc.user:')) {
      cachedOidcKey = key
      try {
        return JSON.parse(localStorage.getItem(key)!)
      } catch {
        return null
      }
    }
  }
  return null
}

// Get the freshest token: prefer sessionStorage over React state
function getFreshToken(): string | undefined {
  const stored = getStoredOidcUser()
  if (stored?.access_token) return stored.access_token
  return getToken?.()
}

// True if token will expire within the next 30 seconds
function isTokenExpiring(): boolean {
  const stored = getStoredOidcUser()
  if (!stored?.expires_at) return false
  return stored.expires_at < Date.now() / 1000 + 30
}

export function hasToken(): boolean {
  return !!getFreshToken()
}

export function getAccessToken(): string | undefined {
  return getFreshToken()
}

/**
 * Did a token refresh fail because there is no connection (as opposed to the
 * sign-in having really ended)? Offline, the app keeps working from saved
 * data, so this must not send anyone to the login page.
 */
export function isNetworkFailure(err: unknown): boolean {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return true
  return err instanceof TypeError
}

async function doRefresh(): Promise<string | undefined> {
  if (!refreshToken) return undefined
  // Deduplicate: if a refresh is already in flight, share the same promise
  if (refreshInFlight) return refreshInFlight
  refreshInFlight = refreshToken().finally(() => {
    refreshInFlight = null
  })
  return refreshInFlight
}

const STATUS_MESSAGES: Record<number, string> = {
  413: 'That file is too large.',
  429: 'Too many requests. Try again in a moment.',
  502: "Can't reach the server. Try again in a moment.",
  503: "Can't reach the server. Try again in a moment.",
  504: 'The server took too long to answer. Try again.',
}

// FastAPI validation errors (422) carry a list of {loc, msg}; others a string.
// Proxy errors (HTML bodies) and HTTP/2 responses have neither, so fall back
// to something readable rather than an empty message.
function errorMessage(status: number, detail: unknown): string {
  if (Array.isArray(detail) && detail[0]?.msg) {
    const field = [...(detail[0].loc ?? [])].reverse().find((p) => typeof p === 'string' && p !== 'body')
    const label = field ? `${field[0].toUpperCase()}${field.slice(1).replace(/_/g, ' ')}: ` : ''
    return `${label}${String(detail[0].msg).replace(/^Value error, /, '')}`
  }
  if (typeof detail === 'string' && detail) return detail
  return STATUS_MESSAGES[status] ?? 'Something went wrong. Please try again.'
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  // Pre-flight: proactively refresh if token expires within 30s
  if (isTokenExpiring() && refreshToken) {
    try {
      await doRefresh()
    } catch (err) {
      // No connection: fail like any other request that cannot get out
      if (isNetworkFailure(err)) throw new TypeError('offline')
      console.error('[auth] pre-flight token refresh failed', err)
      onSessionExpired?.()
      throw new ApiError(401, 'Session expired')
    }
  }

  let token = getFreshToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string>),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }

  let response = await fetch(`/api${path}`, { ...options, headers })

  // Safety net: if we still get 401, try one refresh cycle
  if (response.status === 401 && refreshToken) {
    try {
      const newToken = await doRefresh()
      if (newToken && newToken !== token) {
        headers['Authorization'] = `Bearer ${newToken}`
        response = await fetch(`/api${path}`, { ...options, headers })
      }
    } catch (err) {
      if (isNetworkFailure(err)) throw new TypeError('offline')
      console.error('[auth] token refresh after 401 failed', err)
      onSessionExpired?.()
      throw new ApiError(401, 'Session expired')
    }
  }

  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new ApiError(response.status, errorMessage(response.status, body?.detail))
  }

  if (response.status === 204) return undefined as T
  return response.json()
}
