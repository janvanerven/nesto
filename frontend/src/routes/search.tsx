import { createFileRoute, Link, Navigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { useEffect, useRef, useState } from 'react'
import { useHouseholds } from '@/api/households'
import { useSearch, type SearchHit } from '@/api/search'
import { Card } from '@/components/ui'

export const Route = createFileRoute('/search')({
  component: SearchPage,
})

const KIND_LABEL: Record<SearchHit['kind'], string> = {
  reminder: 'Reminders',
  event: 'Calendar',
  list: 'Lists',
  item: 'List items',
  person: 'People',
  address: 'Addresses',
  card: 'Cards',
  note: 'Board',
}

function SearchPage() {
  const auth = useAuth()
  const { data: households } = useHouseholds()
  const [text, setText] = useState('')
  const [term, setTerm] = useState('')
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => input.current?.focus(), [])
  // Search as you type, but not on every keystroke
  useEffect(() => {
    const timer = setTimeout(() => setTerm(text), 250)
    return () => clearTimeout(timer)
  }, [text])

  const householdId = households?.[0]?.id ?? ''
  const { data: hits, isFetching, isError } = useSearch(householdId, term)

  if (!auth.user) return <Navigate to="/login" />

  const ready = term.trim().length >= 2
  const groups = new Map<SearchHit['kind'], SearchHit[]>()
  for (const hit of ready ? hits ?? [] : []) groups.set(hit.kind, [...(groups.get(hit.kind) ?? []), hit])

  return (
    <div className="pb-4">
      <h1 className="text-2xl font-extrabold text-text mt-2 mb-4">Search</h1>
      <input
        ref={input}
        type="search"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Reminders, events, lists, people..."
        aria-label="Search"
        className="w-full px-4 py-3 mb-4 rounded-[var(--radius-input)] border-2 border-text/10 bg-surface text-text text-base placeholder:text-text-muted/50 focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20"
      />

      {!ready ? (
        <p className="text-sm text-text-muted text-center py-8">Type at least two letters.</p>
      ) : isError ? (
        <Card className="text-center py-8">
          <p className="font-semibold text-text">Search needs a connection</p>
          <p className="text-sm text-text-muted mt-1">Try again when you are back online.</p>
        </Card>
      ) : !hits ? (
        <div className="h-16 bg-surface rounded-[var(--radius-card)] animate-pulse" />
      ) : hits.length === 0 ? (
        <Card className="text-center py-8">
          <p className="font-semibold text-text">Nothing found for “{term.trim()}”</p>
        </Card>
      ) : (
        <div className={`space-y-5 transition-opacity ${isFetching ? 'opacity-60' : ''}`}>
          {[...groups.entries()].map(([kind, rows]) => (
            <section key={kind}>
              <h2 className="text-sm font-bold text-text-muted mb-2">{KIND_LABEL[kind]}</h2>
              <ul className="space-y-2">
                {rows.map((hit) => (
                  <li key={`${hit.kind}-${hit.id}`}>
                    <Link to={hit.url} className="block">
                      <Card interactive>
                        <p className="font-semibold text-text break-words">{hit.title}</p>
                        {hit.subtitle && <p className="text-sm text-text-muted break-words">{hit.subtitle}</p>}
                      </Card>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  )
}
