import type { ButtonHTMLAttributes } from 'react'
import { Plus } from 'lucide-react'

interface FabProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** Kept for callers; the button no longer pulses (empty states carry the invitation). */
  pulse?: boolean
}

/** The page's one primary action, floating above the bottom nav. */
export function Fab({ pulse: _pulse, children: _children, ...props }: Readonly<FabProps>) {
  return (
    <button
      aria-label="Add"
      className="
        fixed bottom-20 right-4 z-50
        w-14 h-14 rounded-[var(--radius-card)]
        bg-primary text-on-primary
        shadow-[var(--shadow-fab)]
        flex items-center justify-center
        transition-colors active:translate-y-px
        hover:bg-[color-mix(in_srgb,var(--color-primary)_86%,var(--color-text))]
      "
      {...props}
    >
      <Plus size={24} strokeWidth={1.75} aria-hidden="true" />
    </button>
  )
}
