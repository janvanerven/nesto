import { WebStorageStateStore } from 'oidc-client-ts'

/**
 * Which provider people sign in with. It is set in Nesto itself (Settings, by
 * the person who set Nesto up, or first of all with the backup code) and asked
 * of the backend when the app starts: nothing about it is built into the app or
 * written into the frontend container. The last answer is kept on the device,
 * so the app also starts offline and without waiting.
 */
export interface SignInConfig {
  authority: string
  client_id: string
}

const SAVED_KEY = 'nesto-sign-in'

function sameConfig(a: SignInConfig | null, b: SignInConfig | null): boolean {
  return a?.authority === b?.authority && a?.client_id === b?.client_id
}

function readSaved(): SignInConfig | null {
  try {
    const saved = JSON.parse(localStorage.getItem(SAVED_KEY) ?? 'null')
    return saved && typeof saved.authority === 'string' && typeof saved.client_id === 'string' && saved.authority
      ? { authority: saved.authority, client_id: saved.client_id }
      : null
  } catch {
    return null
  }
}

function remember(config: SignInConfig | null): void {
  try {
    if (config) localStorage.setItem(SAVED_KEY, JSON.stringify(config))
    else localStorage.removeItem(SAVED_KEY)
  } catch {
    // Private browsing: asked again at the next start
  }
}

/** The provider as the server has it now; `undefined` when the server can't be asked. */
async function ask(): Promise<SignInConfig | null | undefined> {
  try {
    const response = await fetch('/api/sign-in', { headers: { Accept: 'application/json' } })
    if (!response.ok) return undefined
    const oidc = (await response.json())?.oidc
    if (!oidc) return null
    return typeof oidc.authority === 'string' && typeof oidc.client_id === 'string'
      ? { authority: oidc.authority, client_id: oidc.client_id }
      : undefined
  } catch {
    return undefined
  }
}

let current: SignInConfig | null = null
let confirmed: Promise<boolean> = Promise.resolve(false)

/**
 * Find out how people sign in, before the app is shown. Uses what this device
 * remembers and checks it with the server meanwhile; when the server says
 * something else (the provider was changed in Settings), the app starts again
 * with that.
 */
export async function loadSignIn(): Promise<SignInConfig | null> {
  const saved = readSaved()
  const asked = ask()
  confirmed = asked.then((fresh) => !!fresh && sameConfig(fresh, saved ?? fresh))
  if (saved) {
    current = saved
    void asked.then((fresh) => {
      if (fresh !== undefined && !sameConfig(fresh, saved)) {
        remember(fresh)
        window.location.reload()
      }
    })
    return current
  }
  current = (await asked) ?? null
  remember(current)
  return current
}

/** After the provider was changed on this device: start the app again with what the server now says. */
export async function restartWithNewSignIn(to = '/login'): Promise<void> {
  const fresh = await ask()
  if (fresh !== undefined) remember(fresh)
  window.location.assign(to)
}

/** Is single sign-on set up? When not, the backup code is the only way in. */
export function signInReady(): boolean {
  return current !== null
}

/**
 * Does the server say, just now, that people sign in with the provider in use? Not when it can't be
 * reached, or when this device remembers an old provider (the app is then about to start again).
 */
export function signInConfirmed(): Promise<boolean> {
  return confirmed
}

/** Where oidc-client-ts keeps the signed-in person for the provider in use. */
export function oidcUserKey(): string | null {
  return current ? `oidc.user:${current.authority}:${current.client_id}` : null
}

export function oidcSettings() {
  return {
    // Without a provider nothing is ever asked of these two; they only have to be there
    authority: current?.authority ?? `${window.location.origin}/no-sign-in-yet`,
    client_id: current?.client_id ?? 'nesto',
    redirect_uri: `${window.location.origin}/callback`,
    scope: 'openid profile email offline_access',
    response_type: 'code',
    automaticSilentRenew: true,
    userStore: new WebStorageStateStore({ store: window.localStorage }),
  }
}
