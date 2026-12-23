import { useEffect } from 'react'
import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { getAccessToken } from '@/api/client'
import { pendingOfflineChanges } from '@/offline/define'

/** Topic named by the server -> query keys to refresh. */
const TOPIC_KEYS: Record<string, string[]> = {
  tasks: ['tasks', 'task-stats'],
  meals: ['meals'],
  expenses: ['expenses'],
  events: ['events'],
  lists: ['lists', 'list-items', 'recipes'],
  cards: ['cards'],
  contacts: ['contacts', 'birthdays'],
  notices: ['notices'],
  // comment counts are shown on reminders and events
  comments: ['comments', 'tasks', 'events'],
  households: ['households'],
  'ai-settings': ['ai-settings'],
  documents: ['sekura'],
  inbox: ['inbox'],
}

function refresh(qc: QueryClient, topics: string[]) {
  // While our own changes are still being sent, a refresh would briefly undo
  // the ones that have not arrived yet. The queue refreshes when it is empty.
  if (pendingOfflineChanges(qc) > 0) return
  for (const key of new Set(topics.flatMap((topic) => TOPIC_KEYS[topic] ?? []))) {
    qc.invalidateQueries({ queryKey: [key] })
  }
}

/** Refresh everything of the household, when something changed but not what. */
export function refreshHousehold(qc: QueryClient) {
  refresh(qc, Object.keys(TOPIC_KEYS))
}

const MIN_RETRY_MS = 2_000
const MAX_RETRY_MS = 60_000

/**
 * Keep this device in step with the rest of the household.
 *
 * Holds one server-sent event stream open while the app is visible and online.
 * Each message only names what changed; the data comes through the normal
 * queries. EventSource cannot send the sign-in token as a header, so this
 * reads the stream with fetch instead.
 */
export function useLiveUpdates(householdId: string | undefined) {
  const qc = useQueryClient()

  useEffect(() => {
    if (!householdId) return
    let stopped = false
    let controller: AbortController | null = null
    let retryTimer: ReturnType<typeof setTimeout> | undefined
    let retryMs = MIN_RETRY_MS
    let missedWhileAway = false

    const connect = async () => {
      if (stopped || controller || document.hidden || !navigator.onLine) return
      const token = getAccessToken()
      if (!token) return
      controller = new AbortController()
      const mine = controller
      try {
        const response = await fetch(`/api/households/${householdId}/stream`, {
          headers: { Authorization: `Bearer ${token}`, Accept: 'text/event-stream' },
          signal: mine.signal,
        })
        if (!response.ok || !response.body) throw new Error(`stream ${response.status}`)
        retryMs = MIN_RETRY_MS
        if (missedWhileAway) {
          // Anything may have changed while the stream was down
          missedWhileAway = false
          if (pendingOfflineChanges(qc) === 0) qc.invalidateQueries()
        }
        const reader = response.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''
        for (;;) {
          const { done, value } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          let end: number
          while ((end = buffer.indexOf('\n\n')) !== -1) {
            const block = buffer.slice(0, end)
            buffer = buffer.slice(end + 2)
            for (const line of block.split('\n')) {
              if (!line.startsWith('data:')) continue
              try {
                const message = JSON.parse(line.slice(5)) as { topics?: string[] }
                if (Array.isArray(message.topics)) refresh(qc, message.topics)
              } catch {
                // not ours: ignore
              }
            }
          }
        }
      } catch {
        // dropped, refused or aborted: reconnect below
      }
      if (controller === mine) controller = null
      if (stopped || mine.signal.aborted) return
      // The server ends streams periodically; a clean end reconnects quickly
      missedWhileAway = true
      retryTimer = setTimeout(connect, retryMs)
      retryMs = Math.min(retryMs * 2, MAX_RETRY_MS)
    }

    const disconnect = () => {
      clearTimeout(retryTimer)
      controller?.abort()
      controller = null
    }

    const onVisibility = () => {
      if (document.hidden) {
        // No point holding a connection for a backgrounded tab or a locked phone
        disconnect()
        missedWhileAway = true
      } else {
        retryMs = MIN_RETRY_MS
        void connect()
      }
    }
    const onOnline = () => {
      retryMs = MIN_RETRY_MS
      missedWhileAway = true
      void connect()
    }
    const onOffline = () => disconnect()

    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('online', onOnline)
    window.addEventListener('offline', onOffline)
    void connect()

    return () => {
      stopped = true
      disconnect()
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('online', onOnline)
      window.removeEventListener('offline', onOffline)
    }
  }, [householdId, qc])
}
