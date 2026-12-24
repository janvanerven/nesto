import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { BottomSheet, Button, EmptyState, Mascot, SheetTitle } from '@/components/ui'
import { refreshHousehold } from '@/live/use-live-updates'
import { useOnline } from '@/offline/offline-banner'
import { useCelesteStore } from '@/stores/celeste-store'
import { useThemeStore } from '@/stores/theme-store'
import { createCelesteLink, type FrameStatus } from './celeste-link'

/**
 * What opens Céleste from a page: a row on Home, a card on More. Only rendered
 * where her address is set.
 */
export function CelesteRow({ className = '', children }: { readonly className?: string; readonly children?: ReactNode }) {
  const show = useCelesteStore((s) => s.show)
  return (
    <button
      type="button"
      onClick={(event) => show(event.currentTarget)}
      aria-haspopup="dialog"
      className={`w-full flex items-center gap-2 p-2 rounded-[var(--radius-card)] border border-edge bg-surface text-left text-base text-text-muted hover:bg-tint ${className}`}
    >
      <Mascot who="celeste" size={40} />
      {children ?? 'Ask Céleste'}
    </button>
  )
}

/**
 * The page of the separate Céleste service, in place of Nesto's own assistant:
 * there she works with the agent she keeps for Nesto, which reads the household
 * and proposes changes. Rendered once, at the root of the app, so every page can
 * open it. The frame is made on first open and then kept, so neither closing
 * the sheet nor going to another page ends the conversation.
 */
export function CelesteSheet({ origin }: { readonly origin: string }) {
  const qc = useQueryClient()
  const online = useOnline()
  const mode = useThemeStore((s) => s.resolved)
  const { open, opened, close } = useCelesteStore()
  const [attempt, setAttempt] = useState(0)
  const [status, setStatus] = useState<FrameStatus>('loading')
  const frameRef = useRef<HTMLIFrameElement>(null)

  const [link] = useState(() =>
    createCelesteLink({
      origin,
      frameWindow: () => frameRef.current?.contentWindow,
      mode,
      onStatus: setStatus,
      onChanged: () => refreshHousehold(qc),
    }),
  )

  // Never load the frame offline. One that is already in use stays: it may hold
  // a conversation.
  const framed = opened && (online || status === 'ready')

  useEffect(() => {
    window.addEventListener('message', link.receive)
    return () => window.removeEventListener('message', link.receive)
  }, [link])

  useEffect(() => {
    if (!framed) return
    link.start()
    return link.stop
  }, [framed, attempt, link])

  useEffect(() => link.setMode(mode), [mode, link])

  // Signing out takes the shell away, and her frame with it: the next person starts without one
  useEffect(() => () => useCelesteStore.setState({ open: false, opened: false, opener: null }), [])

  return (
    <>
      <BottomSheet open={open} onClose={close} tall keepMounted={opened}>
        {/* Outside the frame, which keeps every touch and key to itself */}
        <div className="px-6 shrink-0">
          <SheetTitle onClose={close}>Céleste</SheetTitle>
        </div>

        <div className="relative flex-1 min-h-0 border-t border-line">
          {!online && !framed && (
            <EmptyState plain title="You're offline">
              Céleste needs a connection to your home network.
            </EmptyState>
          )}
          {framed && status === 'loading' && (
            <p className="absolute inset-x-0 top-8 text-center text-sm text-text-muted animate-pulse">Loading...</p>
          )}
          {framed && status === 'unreachable' && (
            <div role="status" className="text-center">
              <EmptyState plain title="Can't reach Céleste from here">
                She answers only on the home network.
              </EmptyState>
              <Button size="sm" variant="secondary" className="mt-4" onClick={() => setAttempt((n) => n + 1)}>
                Try again
              </Button>
            </div>
          )}
          {/* Loads out of sight, so that a late answer still shows and a browser's error page never does */}
          {framed && (
            <iframe
              key={attempt}
              ref={frameRef}
              src={`${origin}/embed/nesto`}
              title="Céleste"
              sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox"
              referrerPolicy="no-referrer"
              className={`absolute inset-0 w-full h-full border-0 ${status === 'ready' ? '' : 'invisible'}`}
            />
          )}
        </div>
      </BottomSheet>
    </>
  )
}
