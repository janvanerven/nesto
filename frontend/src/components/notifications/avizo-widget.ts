/**
 * The Avizo bell: a button that opens a small panel with the reader's
 * notifications from every app of the household.
 *
 * This is Avizo's own `embed/notifications.js`, written out for Nesto: the same
 * frame, the same messages. The panel is a frame served by Avizo, so Nesto never
 * sees the notifications and needs no key for this; the reader's own Avizo
 * session does the work. Avizo hears the colours around the button and Nesto's
 * address, nothing else. Nesto hears a count, a height and "close".
 *
 * Needs `frame-src <Avizo>` in the Content-Security-Policy (nginx asks the
 * backend for it), and Nesto registered in Avizo with its address, which the
 * backend does at start and when Avizo is connected in Settings.
 */
export type ColourMode = 'light' | 'dark'

/** The names Avizo knows, and the Nesto token each one takes its colour from. */
const COLOURS = {
  canvas: '--color-background',
  surface: '--color-surface',
  text: '--color-text',
  primary: '--color-primary',
  muted: '--color-text-muted',
  line: '--color-line',
} as const

interface Options {
  /** Avizo's origin: the only one listened to and sent to. */
  origin: string
  mode: ColourMode
  label?: string
  onUnread: (unread: number) => void
}

/** What a message from the frame says, with everything left out that isn't as agreed. */
export function readMessage(data: unknown): { close?: true; height?: number; unread?: number } | null {
  const said = (data as { avizo?: unknown } | null)?.avizo
  if (typeof said !== 'object' || said === null) return null
  const { close, height, unread } = said as Record<string, unknown>
  if (close) return { close: true }
  return {
    ...(typeof height === 'number' && Number.isFinite(height) ? { height: Math.max(120, Math.min(height, 2000)) + 2 } : {}),
    ...(typeof unread === 'number' && Number.isFinite(unread) ? { unread: Math.max(0, Math.floor(unread)) } : {}),
  }
}

/** Where the frame starts: the widget page, with the look of Nesto after the #. */
export function widgetAddress(origin: string, mode: ColourMode, here: string, colours: Record<string, string>): string {
  const said = new URLSearchParams({ mode, here })
  for (const [name, colour] of Object.entries(colours)) if (colour) said.set(name, colour)
  return `${origin}/widget#${said}`
}

/** The colours as they are on screen now, light or dark. */
function look(button: HTMLElement): Record<string, string> {
  const probe = document.createElement('span')
  probe.style.display = 'none'
  button.parentNode?.append(probe)
  const found: Record<string, string> = {}
  for (const [name, token] of Object.entries(COLOURS)) {
    probe.style.color = `var(${token})`
    found[name] = getComputedStyle(probe).color
  }
  probe.remove()
  return found
}

/** Attaches the panel to a button. Returns what takes it away again. */
export function attachAvizo(button: HTMLElement, { origin, mode, label = 'Notifications', onUnread }: Options): () => void {
  let open = false
  const colours = look(button)

  button.setAttribute('aria-haspopup', 'dialog')
  button.setAttribute('aria-expanded', 'false')

  // The frame is there from the start, out of sight, so the count is known
  // before the panel is opened.
  const panel = document.createElement('div')
  panel.setAttribute('role', 'dialog')
  panel.setAttribute('aria-label', label)
  Object.assign(panel.style, {
    position: 'fixed', zIndex: '1000', display: 'none', overflow: 'hidden', height: '200px', boxSizing: 'border-box',
    borderRadius: '12px', border: `1px solid ${colours.line}`, background: colours.surface,
    boxShadow: 'var(--shadow-lg)',
  })
  const frame = document.createElement('iframe')
  frame.title = label
  frame.referrerPolicy = 'no-referrer'
  // It may open a link you tap in a new tab. It may not move this page.
  frame.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox')
  Object.assign(frame.style, { border: '0', width: '100%', height: '100%', colorScheme: mode })
  frame.src = widgetAddress(origin, mode, location.origin, colours)
  panel.append(frame)
  document.body.append(panel)

  function place() {
    const at = button.getBoundingClientRect()
    const gap = 8
    const width = Math.min(400, innerWidth - 2 * gap)
    const top = Math.min(at.bottom + gap, innerHeight - 160)
    Object.assign(panel.style, {
      width: `${width}px`,
      left: `${Math.max(gap, Math.min(at.right - width, innerWidth - width - gap))}px`,
      top: `${top}px`,
      maxHeight: `${Math.min(560, innerHeight - top - gap)}px`,
    })
  }

  function show() {
    open = true
    panel.style.display = 'flex'
    place()
    button.setAttribute('aria-expanded', 'true')
    frame.contentWindow?.postMessage({ avizo: { refresh: true } }, origin)
    addEventListener('keydown', onKey)
    addEventListener('resize', place)
    addEventListener('pointerdown', outside, true)
  }

  function hide(giveFocusBack: boolean) {
    if (!open) return
    open = false
    panel.style.display = 'none'
    button.setAttribute('aria-expanded', 'false')
    removeEventListener('keydown', onKey)
    removeEventListener('resize', place)
    removeEventListener('pointerdown', outside, true)
    if (giveFocusBack) button.focus()
  }

  function heard(event: MessageEvent) {
    if (event.origin !== origin || event.source !== frame.contentWindow) return
    const said = readMessage(event.data)
    if (!said) return
    if (said.close) return hide(true)
    if (said.height !== undefined) panel.style.height = `${said.height}px`
    if (said.unread !== undefined) onUnread(said.unread)
  }

  const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') hide(true) }
  const outside = (event: Event) => {
    const target = event.target as Node
    if (!panel.contains(target) && !button.contains(target)) hide(false)
  }
  const toggle = () => (open ? hide(false) : show())

  addEventListener('message', heard)
  button.addEventListener('click', toggle)
  return () => {
    hide(false)
    panel.remove()
    removeEventListener('message', heard)
    button.removeEventListener('click', toggle)
    button.removeAttribute('aria-haspopup')
    button.removeAttribute('aria-expanded')
  }
}
