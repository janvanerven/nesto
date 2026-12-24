/**
 * The app's data cache, kept on the device so Nesto opens and works without a
 * connection: what was loaded last is shown, and changes made offline wait in
 * a queue (see define.ts) that survives closing the app.
 */
import { MutationCache, QueryClient, onlineManager } from '@tanstack/react-query'
import type { PersistedClient, Persister } from '@tanstack/react-query-persist-client'
import { del, get, set } from 'idb-keyval'
import { ApiError } from '@/api/client'
import { showError } from '@/stores/toast-store'
import { OFFLINE_KEY, bindQueryClient, registerOfflineMutations } from './define'
// Importing these registers their offline changes before anything is restored
import '@/api/tasks'
import '@/api/lists'
import '@/api/events'
import '@/api/notices'

const WEEK = 1000 * 60 * 60 * 24 * 7
const STORE_KEY = 'nesto-cache-v1'
const OWNER_KEY = 'nesto-cache-owner'

/** Never written to the device: secrets, and things that only work online. */
const NOT_STORED = new Set(['sekura', 'ai-settings', 'feed-token', 'suggestions', 'integrations', 'server-settings'])

export const queryClient = new QueryClient({
  // Every failed write tells the user why, unless the caller opts out.
  mutationCache: new MutationCache({
    onError: (error, _vars, _ctx, mutation) => {
      if (mutation.meta?.silentError) return
      // 401s are handled by apiFetch (refresh, then redirect to login)
      if (error instanceof ApiError && error.status === 401) return
      if (window.location.pathname === '/onboarding') return
      const offline = !(error instanceof ApiError)
      showError(
        offline
          ? "You're offline. That needs a connection, so it wasn't saved."
          : error.message || "Something went wrong. That change wasn't saved.",
      )
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60,
      // Kept for a week so the last known data is there when offline
      gcTime: WEEK,
      retry: (failureCount, error) => {
        // 4xx won't get better on a retry; only retry network/5xx once
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false
        return failureCount < 1
      },
    },
    mutations: {
      // Changes that cannot be queued fail at once when offline (with a toast)
      // instead of leaving a form on "Saving..." until the connection is back.
      networkMode: 'always',
    },
  },
})

// The browser only reports changes in connectivity, not where it stands when
// the app opens, so an app opened without a connection would think it is
// online. And browsers are occasionally wrong about being offline, which would
// leave changes waiting for an "online" event that never comes: so while
// offline, ask the server now and then.
if (typeof navigator !== 'undefined' && navigator.onLine === false) onlineManager.setOnline(false)
setInterval(() => {
  if (onlineManager.isOnline()) return
  fetch('/api/health', { cache: 'no-store' }).then(
    (r) => r.ok && onlineManager.setOnline(true),
    () => {},
  )
}, 20_000)

bindQueryClient(queryClient)
registerOfflineMutations(queryClient)

// --- Storage -----------------------------------------------------------------

let timer: ReturnType<typeof setTimeout> | undefined
let latest: PersistedClient | undefined

function write() {
  clearTimeout(timer)
  timer = undefined
  if (!latest) return
  const client = latest
  latest = undefined
  // A change that was mid-request when the app closed is sent again on the
  // next start (the server ignores the repeat), so store it as waiting.
  const mutations = client.clientState.mutations.map((m) => ({
    ...m,
    state: { ...m.state, isPaused: true, failureReason: null, error: null },
  }))
  // Offline, a failed refresh marks a query as failed although it still holds
  // the last good data. Store the data; the failure is not worth keeping.
  const queries = client.clientState.queries.map((q) => ({
    ...q,
    state: {
      ...q.state,
      status: 'success' as const,
      fetchStatus: 'idle' as const,
      error: null,
      fetchFailureCount: 0,
      fetchFailureReason: null,
    },
  }))
  set(STORE_KEY, { ...client, clientState: { mutations, queries } }).catch((err) =>
    console.error('[offline] could not save data to this device', err),
  )
}

export const persister: Persister = {
  persistClient: (client) => {
    latest = client
    // Queued changes are written at once; cached reads can wait a moment
    if (client.clientState.mutations.length) write()
    else timer ??= setTimeout(write, 1000)
  },
  restoreClient: () => get<PersistedClient>(STORE_KEY),
  removeClient: () => del(STORE_KEY),
}

if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) write()
  })
  window.addEventListener('pagehide', write)
}

export const persistOptions = {
  persister,
  maxAge: WEEK,
  // A new build may expect different shapes: start clean
  buster: __BUILD_ID__,
  dehydrateOptions: {
    shouldDehydrateQuery: (query: { state: { data: unknown }; queryKey: readonly unknown[] }) =>
      query.state.data !== undefined && !NOT_STORED.has(String(query.queryKey[0])),
    shouldDehydrateMutation: (mutation: { state: { status: string }; options: { mutationKey?: readonly unknown[] } }) =>
      mutation.state.status === 'pending' && mutation.options.mutationKey?.[0] === OFFLINE_KEY,
  },
}

/** After the saved state is back: send what was waiting, then refresh. */
export function onCacheRestored() {
  void queryClient.resumePausedMutations().then(() => queryClient.invalidateQueries())
}

/** Forget everything stored on this device (sign-out, or another person signs in). */
export async function clearLocalData() {
  clearTimeout(timer)
  timer = undefined
  latest = undefined
  queryClient.getMutationCache().clear()
  queryClient.clear()
  localStorage.removeItem(OWNER_KEY)
  await del(STORE_KEY).catch(() => {})
}

/** The cache belongs to one person. Call when the signed-in user is known. */
export function claimCacheFor(userId: string) {
  const owner = localStorage.getItem(OWNER_KEY)
  if (owner && owner !== userId) void clearLocalData().then(() => localStorage.setItem(OWNER_KEY, userId))
  else if (!owner) localStorage.setItem(OWNER_KEY, userId)
}
