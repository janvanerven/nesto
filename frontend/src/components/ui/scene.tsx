import { useState, type ReactNode } from 'react'
import bas from '@/assets/mascots/bas-figure.webp'
import ilse from '@/assets/mascots/ilse-figure.webp'
import bruno from '@/assets/mascots/bruno-figure.webp'
import beatriceBruno from '@/assets/mascots/beatrice-bruno-figure.webp'

// Only the URL of each picture is bundled; the browser loads the one that is shown.
const SCENES = import.meta.glob<string>('@/assets/scenery/*.webp', { eager: true, query: '?url', import: 'default' })

export type Place = 'terrace' | 'market' | 'park' | 'library'
/**
 * Who stands in the scene. Bas (Beatrice's youngest) for first steps, Ilse for
 * numbers, Bruno (the archivist, host of Sekura) for documents, and Beatrice
 * with Bruno only for a cleared inbox.
 */
export type Cast = 'bas' | 'ilse' | 'bas-ilse' | 'bruno' | 'beatrice-bruno'

const FIGURES: Record<Cast, { src: string; height: string }[]> = {
  bas: [{ src: bas, height: '40%' }],
  ilse: [{ src: ilse, height: '52%' }],
  'bas-ilse': [{ src: ilse, height: '52%' }, { src: bas, height: '40%' }],
  bruno: [{ src: bruno, height: '56%' }],
  'beatrice-bruno': [{ src: beatriceBruno, height: '58%' }],
}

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
  /** A place in town, in this season, behind the residents. */
  place?: Place
  cast?: Cast
  /** Text only: for errors, offline and "no search results", where art would be out of place. */
  plain?: boolean
}

/**
 * What a page shows when there is nothing to show yet: a line of guidance over
 * a pale seasonal scene with one or more residents.
 */
export function EmptyState({ title, children, place = 'terrace', cast = 'bas', plain = false }: Readonly<EmptyStateProps>) {
  // Chosen once, so the picture does not change while the page is open
  const [image] = useState(() => (plain ? undefined : sceneUrl(place, currentSeason())))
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
          <div className="scene-cast">
            {FIGURES[cast].map((f) => (
              <img key={f.src} src={f.src} alt="" style={{ height: f.height }} />
            ))}
          </div>
        </div>
      )}
    </section>
  )
}
