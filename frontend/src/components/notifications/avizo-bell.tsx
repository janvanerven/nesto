import { useEffect, useRef, useState } from 'react'
import { Bell } from 'lucide-react'
import { useThemeStore } from '@/stores/theme-store'
import { attachAvizo } from './avizo-widget'

/**
 * The bell on Home when Avizo is set up: the household's shared notification
 * center, where Nesto's own notifications arrive next to those of the other apps.
 */
export function AvizoBell({ origin }: { readonly origin: string }) {
  const mode = useThemeStore((s) => s.resolved)
  const ref = useRef<HTMLButtonElement>(null)
  const [unread, setUnread] = useState(0)

  // Again when the colours change: the frame is told them once, as it starts.
  useEffect(() => (ref.current ? attachAvizo(ref.current, { origin, mode, onUnread: setUnread }) : undefined), [origin, mode])

  return (
    <button
      ref={ref}
      type="button"
      aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}
      className="relative w-10 h-10 rounded-lg flex items-center justify-center text-text-muted hover:bg-tint"
    >
      <Bell size={20} strokeWidth={1.75} aria-hidden="true" />
      {!!unread && (
        <span className="absolute top-1 right-1 min-w-[1.1rem] h-[1.1rem] px-1 rounded-full bg-primary text-on-primary text-[0.65rem] font-bold flex items-center justify-center">
          {unread > 9 ? '9+' : unread}
        </span>
      )}
    </button>
  )
}
