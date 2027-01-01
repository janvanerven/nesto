/**
 * Going straight to single sign-on when the app is opened, and when not to: after signing out of
 * this app, after an attempt that brought nobody back, and when the address asks for the page.
 * The same in every app: see sign-in.md in the principles repository.
 */
const OUT = 'sign-in.out'
const TRIED = 'sign-in.tried'
const WANTED = 'sign-in.wanted'

/** At the start, before the router leads to the sign-in page and drops what the address says. */
export function opened(): void {
  if (!['/login', '/callback', '/setup'].includes(location.pathname)) rememberPage()
  try {
    // Kept for this tab, so that a reload of the sign-in page stays there too
    if (new URLSearchParams(location.search).get('signin') === 'manual') sessionStorage.setItem(TRIED, '1')
  } catch {
    // Without storage goStraight() never leaves the page either
  }
}

/** Somebody signed out on purpose. Kept in this browser until the next sign-in. */
export function signedOut(): void {
  try {
    localStorage.setItem(OUT, '1')
    sessionStorage.removeItem(WANTED)
  } catch {
    // Without storage goStraight() never leaves the page either
  }
}

/** Somebody is signed in: the next time may go straight again. */
export function signedIn(): void {
  try {
    localStorage.removeItem(OUT)
    sessionStorage.removeItem(TRIED)
  } catch {
    // Nothing was kept
  }
}

/** Leaves for the sign-in service, once. False when the app's own sign-in page should show. */
export function goStraight(leave: () => void): boolean {
  if (window.top !== window.self) return false
  try {
    if (localStorage.getItem(OUT) || sessionStorage.getItem(TRIED)) return false
    sessionStorage.setItem(TRIED, '1')
  } catch {
    return false // An attempt that can't be remembered could go round for ever
  }
  leave()
  return true
}

/** Keeps the page that was asked for, before leaving it to sign in. */
export function rememberPage(): void {
  const url = new URL(location.href)
  url.searchParams.delete('signin')
  url.searchParams.delete('error')
  try {
    sessionStorage.setItem(WANTED, url.pathname + url.search + url.hash)
  } catch {
    // Signing in then leads to the home page
  }
}

/** The page that was asked for, once: a path within the app, or nothing. */
export function wantedPage(): string | null {
  try {
    const page = sessionStorage.getItem(WANTED)
    sessionStorage.removeItem(WANTED)
    return page && /^\/(?![/\\])/.test(page) ? page : null
  } catch {
    return null
  }
}
