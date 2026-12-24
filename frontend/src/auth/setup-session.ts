/**
 * A set-up session: what signing in with the backup code gives. The code only
 * works while Nesto has no sign-in provider. The session opens the settings of
 * Nesto as a whole (the /setup page) and nothing else; it is not a person and
 * has no household. Kept for this tab only, and over when single sign-on is
 * saved, when Nesto restarts, or after two hours, whichever comes first.
 */
const KEY = 'nesto-setup-session'

interface Saved {
  token: string
  until: number
}

function read(): Saved | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as Saved | null
    if (saved && typeof saved.token === 'string' && saved.until > Date.now()) return saved
  } catch {
    // fall through
  }
  return null
}

export function setupToken(): string | null {
  return read()?.token ?? null
}

export function endSetupSession(): void {
  try {
    sessionStorage.removeItem(KEY)
  } catch {
    // nothing kept, nothing to remove
  }
}

/** On the set-up page the app speaks for the set-up session, everywhere else for the person. */
export function inSetup(): boolean {
  return window.location.pathname === '/setup' && setupToken() !== null
}

export class CodeError extends Error {}

/** Start a set-up session with the backup code from Nesto's log. */
export async function signInWithCode(code: string): Promise<void> {
  let response: Response
  try {
    response = await fetch('/api/sign-in/code', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code }),
    })
  } catch {
    throw new CodeError("Nesto can't be reached. Check your connection and try again.")
  }
  const body = await response.json().catch(() => ({}))
  if (!response.ok || typeof body?.token !== 'string') {
    throw new CodeError(typeof body?.detail === 'string' ? body.detail : 'Not signed in. Try again.')
  }
  sessionStorage.setItem(KEY, JSON.stringify({ token: body.token, until: Date.now() + (body.expires_in ?? 3600) * 1000 }))
}
