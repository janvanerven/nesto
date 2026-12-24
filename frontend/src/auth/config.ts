import { WebStorageStateStore } from 'oidc-client-ts'

const cfg = (window as any).__NESTO_CONFIG__ || {}

export const oidcConfig = {
  authority: cfg.OIDC_AUTHORITY || import.meta.env.VITE_OIDC_AUTHORITY || '',
  client_id: cfg.OIDC_CLIENT_ID || import.meta.env.VITE_OIDC_CLIENT_ID || '',
  redirect_uri: cfg.OIDC_REDIRECT_URI || import.meta.env.VITE_OIDC_REDIRECT_URI || `${window.location.origin}/callback`,
  post_logout_redirect_uri: window.location.origin,
  scope: 'openid profile email offline_access',
  response_type: 'code',
  automaticSilentRenew: true,
  userStore: new WebStorageStateStore({ store: window.localStorage }),
}

/**
 * The origin of a usable address for a service shown in a frame (Céleste, Avizo),
 * or '' when it is not one: https and a plain host name, no path. The two
 * container start scripts, docker-entrypoint.sh and nginx/40-frame-src.sh, take
 * only such an https origin. This takes the same and, for development
 * (VITE_CELESTE_URL, VITE_AVIZO_URL), http on this machine.
 */
function frameOriginOf(address: string): string {
  const label = '[a-z0-9]([a-z0-9-]*[a-z0-9])?'
  const allowed = new RegExp(
    String.raw`^(https://${label}(\.${label})*|http://(localhost|127\.0\.0\.1))(:[1-9][0-9]{0,4})?/?$`,
    'i',
  )
  if (!allowed.test(address)) return ''
  try {
    return new URL(address).origin
  } catch {
    return ''
  }
}

/** Where the separate Céleste service runs. Empty: Nesto shows its own assistant box. */
export const celesteOrigin: string = frameOriginOf(cfg.CELESTE_URL || import.meta.env.VITE_CELESTE_URL || '')

/** Where Avizo, the shared notification center, runs. Empty: the bell opens Nesto's own inbox. */
export const avizoOrigin: string = frameOriginOf(cfg.AVIZO_URL || import.meta.env.VITE_AVIZO_URL || '')

export const vapidPublicKey: string =
  cfg.VAPID_PUBLIC_KEY || import.meta.env.VITE_VAPID_PUBLIC_KEY || ''
