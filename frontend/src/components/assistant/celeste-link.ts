/**
 * The messages between Nesto and Céleste's page in the frame. The shape is a
 * fixed contract with the Céleste service. Nesto tells the page only whether it
 * is light or dark: no names, nothing of the household.
 */
export const READY_TIMEOUT_MS = 8000

export type ColourMode = 'light' | 'dark'
export type FrameStatus = 'loading' | 'ready' | 'unreachable'

interface LinkOptions {
  /** Céleste's origin: the only one listened to and sent to. */
  origin: string
  /** The window inside the frame, while there is one. */
  frameWindow: () => Window | null | undefined
  mode: ColourMode
  onStatus: (status: FrameStatus) => void
  /** Céleste changed something in Nesto; she does not say what. */
  onChanged: () => void
}

export function createCelesteLink({ origin, frameWindow, mode, onStatus, onChanged }: LinkOptions) {
  let ready = false
  let timer: ReturnType<typeof setTimeout> | undefined

  function sendOpen() {
    if (ready) frameWindow()?.postMessage({ source: 'celeste', v: 1, type: 'open', mode }, origin)
  }

  return {
    /** A new frame started loading: she has a few seconds to answer. */
    start() {
      ready = false
      clearTimeout(timer)
      onStatus('loading')
      timer = setTimeout(() => onStatus('unreachable'), READY_TIMEOUT_MS)
    },
    stop() {
      ready = false
      clearTimeout(timer)
    },
    setMode(next: ColourMode) {
      if (next === mode) return
      mode = next
      sendOpen()
    },
    receive(event: Pick<MessageEvent, 'source' | 'origin' | 'data'>) {
      const frame = frameWindow()
      if (!frame || event.source !== frame || event.origin !== origin) return
      const message = event.data as { source?: unknown; v?: unknown; type?: unknown; signedIn?: unknown } | null
      if (message?.source !== 'celeste' || message.v !== 1) return
      if (message.type === 'ready' && typeof message.signedIn === 'boolean') {
        ready = true
        clearTimeout(timer)
        onStatus('ready')
        sendOpen()
      } else if (message.type === 'changed') {
        onChanged()
      }
    },
  }
}
