import type { ReactNode } from 'react'
import beatrice from '@/assets/mascots/beatrice.webp'
import celeste from '@/assets/mascots/celeste.webp'
import ilse from '@/assets/mascots/ilse.webp'

/**
 * The residents who appear in Nesto (Canal Town design system):
 * Beatrice hosts the app, Céleste fronts the assistant, Ilse the numbers.
 * Bas, the junior helper, only appears as a full figure in scenes.
 */
const PORTRAITS = { beatrice, celeste, ilse } as const
export type MascotName = keyof typeof PORTRAITS

/** Round portrait. Decorative: the name is said in the text next to it. */
export function Mascot({ who, size = 44, className = '' }: Readonly<{ who: MascotName; size?: number; className?: string }>) {
  return (
    <img
      src={PORTRAITS[who]}
      alt=""
      width={size}
      height={size}
      className={`rounded-full bg-illustration shrink-0 ${className}`}
      style={{ width: size, height: size }}
    />
  )
}

/** A resident saying one short thing. Use sparingly, and never during a busy task. */
export function MascotSays({ who, name, children, className = '' }: Readonly<{
  who: MascotName
  name: string
  children: ReactNode
  className?: string
}>) {
  return (
    <div className={`flex items-center gap-3 ${className}`}>
      <Mascot who={who} />
      <div className="min-w-0">
        <p className="eyebrow">{name}</p>
        <p className="text-sm text-text">{children}</p>
      </div>
    </div>
  )
}
