/**
 * Changes that work without a connection.
 *
 * Each one is described once, here in data rather than inside a component,
 * because a change made offline may be sent long after the screen that made it
 * is gone, or after the app was closed and reopened. A definition says how to
 * send the change, how to show it straight away, and what to refresh once the
 * server has answered.
 *
 * Queued changes are sent one at a time, in the order they were made (adding
 * an item, then ticking it). New things get their id from the app, and the
 * server treats a repeated create as the same one, so a change that is sent
 * twice after a dropped connection cannot produce a duplicate.
 */
import { useMemo } from 'react'
import {
  onlineManager,
  useMutation,
  type MutateOptions,
  type QueryClient,
  type QueryKey,
} from '@tanstack/react-query'
import { ApiError, apiFetch } from '@/api/client'
import { useToastStore } from '@/stores/toast-store'

export const OFFLINE_KEY = 'offline'

export interface OfflineDef<V, R> {
  /** Stable name; queued changes are stored under it across restarts. */
  name: string
  request: (v: V) => { method: 'POST' | 'PATCH' | 'DELETE'; path: string; body?: unknown }
  /** Show the change on screen before the server has confirmed it. */
  apply: (qc: QueryClient, v: V) => void
  /** What the caller gets back when the change is queued rather than confirmed. */
  provisional?: (qc: QueryClient, v: V) => R
  /** Query key prefixes to refresh once the server has answered. */
  touches: (v: V) => QueryKey[]
}

const registry: OfflineDef<never, unknown>[] = []
const dirty = new Map<string, QueryKey>()

export function defineOffline<V, R = unknown>(def: OfflineDef<V, R>): OfflineDef<V, R> {
  registry.push(def as unknown as OfflineDef<never, unknown>)
  return def
}

/** The server is unreachable or restarting: keep the change and try again. */
function isTransient(error: unknown): boolean {
  if (!(error instanceof ApiError)) return true // fetch itself failed
  return error.status === 502 || error.status === 503 || error.status === 504
}

export function pendingOfflineChanges(qc: QueryClient): number {
  return qc.isMutating({ mutationKey: [OFFLINE_KEY] })
}

export function registerOfflineMutations(qc: QueryClient) {
  for (const def of registry as unknown as OfflineDef<unknown, unknown>[]) {
    qc.setMutationDefaults([OFFLINE_KEY, def.name], {
      // Runs strictly one after the other, across all kinds of change
      scope: { id: OFFLINE_KEY },
      networkMode: 'online',
      retry: (_count, error) => isTransient(error),
      retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 10_000),
      mutationFn: async (v: unknown) => {
        const { method, path, body } = def.request(v)
        try {
          return await apiFetch<unknown>(path, {
            method,
            body: body === undefined ? undefined : JSON.stringify(body),
          })
        } catch (error) {
          // Deleting something that is already gone is what was asked for
          if (method === 'DELETE' && error instanceof ApiError && error.status === 404) return undefined
          throw error
        }
      },
      onError: (_error, v: unknown) => {
        // The server said no: show what is really there
        for (const key of def.touches(v)) dirty.set(JSON.stringify(key), key)
      },
      onSettled: () => {
        // Refresh once the queue is empty; refreshing in between would briefly
        // undo the changes that are still waiting.
        if (pendingOfflineChanges(qc) > 1) return
        const keys = [...dirty.values()]
        dirty.clear()
        for (const queryKey of keys) void qc.invalidateQueries({ queryKey })
      },
    })
  }
}

/** Matches how long a toast stays up. */
const UNDO_WINDOW_MS = 5000

/** How long a caller waits for the server before the change counts as queued. */
const QUEUED_AFTER_MS = 4000

/**
 * A mutation hook for an offline-capable change. `mutate`/`mutateAsync` settle
 * with the server's answer when it comes quickly, and otherwise as soon as the
 * change is safely queued, so forms close instead of waiting for a connection.
 */
export function useOfflineMutation<V, R, Input>(def: OfflineDef<V, R>, toVariables: (input: Input) => V) {
  const mutation = useMutation<R, Error, V>({ mutationKey: [OFFLINE_KEY, def.name] })
  const { mutateAsync: send, isPending, isPaused } = mutation

  return useMemo(() => {
    const mutateAsync = async (input: Input): Promise<R> => {
      const qc = qcOf()
      const variables = toVariables(input)
      const keys = def.touches(variables)
      // An answer that is already on its way would overwrite what we show now
      await Promise.all(keys.map((queryKey) => qc.cancelQueries({ queryKey })))
      // Shown now, at the moment of the tap, not when its turn in the queue
      // comes: offline that could be hours later.
      const provisional = def.provisional?.(qc, variables) as R
      def.apply(qc, variables)
      for (const key of keys) dirty.set(JSON.stringify(key), key)

      const sent = send(variables)
      const queued = () => provisional
      if (!onlineManager.isOnline() || navigator.onLine === false) {
        sent.catch(() => {}) // reported by the global error toast when it is finally sent
        return Promise.resolve(queued())
      }
      return Promise.race([
        sent,
        new Promise<R>((resolve) =>
          setTimeout(() => {
            sent.catch(() => {})
            resolve(queued())
          }, QUEUED_AFTER_MS),
        ),
      ])
    }
    const mutate = (input: Input, options?: Pick<MutateOptions<R, Error, Input>, 'onSuccess' | 'onError'>) => {
      mutateAsync(input).then(
        (result) => options?.onSuccess?.(result, input, undefined, undefined as never),
        (error: Error) => options?.onError?.(error, input, undefined, undefined as never),
      )
    }
    /**
     * Do it on screen now, send it in a few seconds, and offer Undo meanwhile.
     * For deletes: nothing has left the device until the toast is gone, so
     * Undo simply puts back what was there.
     */
    const undoable = async (input: Input, message: string): Promise<void> => {
      const qc = qcOf()
      const variables = toVariables(input)
      const keys = def.touches(variables)
      await Promise.all(keys.map((queryKey) => qc.cancelQueries({ queryKey })))
      const before = keys.flatMap((queryKey) => qc.getQueriesData({ queryKey }))
      def.apply(qc, variables)
      let undone = false
      const commit = () => {
        if (undone) return
        undone = true // only once
        for (const key of keys) dirty.set(JSON.stringify(key), key)
        send(variables).catch(() => {})
      }
      const timer = setTimeout(commit, UNDO_WINDOW_MS)
      useToastStore.getState().show(message, 'info', {
        label: 'Undo',
        run: () => {
          if (undone) return
          undone = true
          clearTimeout(timer)
          for (const [key, data] of before) qc.setQueryData(key, data)
        },
      })
    }
    return {
      mutate,
      mutateAsync,
      undoable,
      // "Saving..." only while we are actually talking to the server
      isPending: isPending && !isPaused,
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [send, isPending, isPaused])
}

let client: QueryClient | null = null
export function bindQueryClient(qc: QueryClient) {
  client = qc
}
function qcOf(): QueryClient {
  if (!client) throw new Error('query client not bound')
  return client
}

/** Rewrite every cached list under a key prefix (all filters, all date ranges). */
export function patchCached<T>(
  qc: QueryClient,
  prefix: QueryKey,
  update: (rows: T[], key: QueryKey) => T[],
) {
  for (const [key, rows] of qc.getQueriesData<T[]>({ queryKey: prefix })) {
    if (Array.isArray(rows)) qc.setQueryData<T[]>(key, update(rows, key))
  }
}

export function newId(): string {
  const c: Crypto = globalThis.crypto
  if (typeof c.randomUUID === 'function') return c.randomUUID()
  // Non-secure contexts (plain http on the home network) have no randomUUID
  const b = c.getRandomValues(new Uint8Array(16))
  b[6] = (b[6] & 0x0f) | 0x40
  b[8] = (b[8] & 0x3f) | 0x80
  const h = [...b].map((x) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}

export function currentUserId(qc: QueryClient): string {
  return qc.getQueryData<{ id: string }>(['user', 'me'])?.id ?? ''
}
