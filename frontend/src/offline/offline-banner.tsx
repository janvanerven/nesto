import { useSyncExternalStore } from 'react'
import { onlineManager, useIsMutating } from '@tanstack/react-query'
import { OFFLINE_KEY } from './define'

export function useOnline(): boolean {
  return useSyncExternalStore(
    (notify) => onlineManager.subscribe(notify),
    () => onlineManager.isOnline(),
    () => true,
  )
}

/** Says when the app is offline and how many changes are waiting to be sent. */
export function OfflineBanner() {
  const online = useOnline()
  const waiting = useIsMutating({ mutationKey: [OFFLINE_KEY] })
  // Being retried: the device thinks it is online but the server does not answer
  const failing = useIsMutating({ mutationKey: [OFFLINE_KEY], predicate: (m) => m.state.failureCount > 0 })
  const changes = `${waiting} ${waiting === 1 ? 'change' : 'changes'}`

  let text: string | null = null
  if (!online) {
    text = waiting
      ? `Offline · ${changes} will be sent when you're back online`
      : 'Offline · showing what was last loaded'
  } else if (failing) {
    text = `Can't reach Nesto · ${changes} waiting to be sent`
  }
  if (!text) return null

  return (
    <div
      role="status"
      aria-live="polite"
      className="sticky top-0 z-40 bg-text text-background text-xs font-medium text-center px-4 py-1.5"
    >
      {text}
    </div>
  )
}
