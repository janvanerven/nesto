import { useState, type ReactNode } from 'react'
import bas from '@/assets/mascots/bas-figure.webp'

// Only the URL of each picture is bundled; the browser loads the one that is shown.
const SCENES = import.meta.glob<string>('@/assets/scenery/*.webp', { eager: true, query: '?url', import: 'default' })

export type Place = 'terrace' | 'market' | 'park' | 'library'
const SEASONS = ['spring', 'summer', 'autumn', 'winter'] as const

/** Meteorological season of today (northern hemisphere). */
export function currentSeason(now = new Date()): (typeof SEASONS)[number] {
  return SEASONS[Math.floor(((now.getMonth() + 10) % 12) / 3)]
}

function sceneUrl(place: Place, season: string): string | undefined {
  const suffix = `/${place}-${season}.webp`
  return Object.entries(SCENES).find(([path]) => path.endsWith(suffix))?.[1]
}

interface EmptyStateProps {
  title: string
  children?: ReactNode
  /** A place in town, in this season, behind the text. Leave out for errors and offline. */
  place?: Place
  /** Bas, Beatrice's youngest, stands in the scene: for first steps and help. */
  helper?: boolean
}

/** What a page shows when there is nothing to show yet. */
export function EmptyState({ title, children, place, helper = false }: EmptyStateProps) {
  // Chosen once, so the picture does not change while the page is open
  const [image] = useState(() => (place ? sceneUrl(place, currentSeason()) : undefined))
  return (
    <section className="text-center pt-6 overflow-hidden">
      <h2 className="text-lg font-semibold text-text">{title}</h2>
      {children && <p className="text-sm text-text-muted mt-1 px-6">{children}</p>}
      {image && (
        <div
          className="scene-art mt-2"
          aria-hidden="true"
          style={{ '--scene-image': `url(${image})` } as React.CSSProperties}
        >
          {helper && <img src={bas} alt="" />}
        </div>
      )}
    </section>
  )
}
