import { useMemo } from 'react'
import type { EventOccurrence } from '@/utils/recurrence'
import { isSameDay, mondayOf } from '@/utils/dates'

const DAY_NAMES = ['M', 'T', 'W', 'T', 'F', 'S', 'S']

/** First cell of the six-week grid that shows the month `date` falls in. */
export function monthGridStart(date: Date): Date {
  return mondayOf(new Date(date.getFullYear(), date.getMonth(), 1))
}

interface MonthGridProps {
  month: Date
  selectedDate: Date
  onSelectDate: (date: Date) => void
  onNavigate: (direction: -1 | 1) => void
  occurrences: EventOccurrence[]
}

export function MonthGrid({ month, selectedDate, onSelectDate, onNavigate, occurrences }: MonthGridProps) {
  const today = useMemo(() => {
    const t = new Date()
    t.setHours(0, 0, 0, 0)
    return t
  }, [])
  const days = useMemo(() => {
    const start = monthGridStart(month)
    return Array.from({ length: 42 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i))
  }, [month])

  // How many things happen on each day, counted once for the whole grid
  const counts = useMemo(() => {
    const byDay = new Map<number, number>()
    for (const occ of occurrences) {
      const first = new Date(occ.occurrenceStart)
      first.setHours(0, 0, 0, 0)
      for (let d = first; d <= occ.occurrenceEnd; d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1)) {
        byDay.set(d.getTime(), (byDay.get(d.getTime()) ?? 0) + 1)
      }
    }
    return byDay
  }, [occurrences])

  const label = month.toLocaleDateString('en', { month: 'long', year: 'numeric' })

  return (
    <div>
      <div className="flex items-center justify-between mb-3">
        <button
          onClick={() => onNavigate(-1)}
          className="w-9 h-9 rounded-full flex items-center justify-center text-text-muted hover:bg-tint transition-colors"
          aria-label="Previous month"
        >
          <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
            <path d="M15 18l-6-6 6-6" />
          </svg>
        </button>
        <p className="text-lg font-bold text-text">{label}</p>
        <button
          onClick={() => onNavigate(1)}
          className="w-9 h-9 rounded-full flex items-center justify-center text-text-muted hover:bg-tint transition-colors"
          aria-label="Next month"
        >
          <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
            <path d="M9 18l6-6-6-6" />
          </svg>
        </button>
      </div>

      <div className="grid grid-cols-7 text-center text-xs font-medium text-text-muted mb-1">
        {DAY_NAMES.map((d, i) => <span key={i}>{d}</span>)}
      </div>
      <div className="grid grid-cols-7 gap-y-1">
        {days.map((day) => {
          const inMonth = day.getMonth() === month.getMonth()
          const selected = isSameDay(day, selectedDate)
          const isToday = isSameDay(day, today)
          const count = Math.min(counts.get(day.getTime()) ?? 0, 3)
          return (
            <button
              key={day.getTime()}
              onClick={() => onSelectDate(day)}
              aria-label={day.toLocaleDateString('en', { weekday: 'long', month: 'long', day: 'numeric' })}
              aria-pressed={selected}
              className="flex flex-col items-center py-1"
            >
              <span
                className={`w-9 h-9 rounded-full flex items-center justify-center text-sm font-semibold transition-colors
                  ${selected ? 'bg-primary text-on-primary' : isToday ? 'text-primary ring-2 ring-primary/40' : inMonth ? 'text-text' : 'text-text-muted/40'}`}
              >
                {day.getDate()}
              </span>
              <span className="flex gap-0.5 h-1.5 mt-0.5">
                {Array.from({ length: count }).map((_, j) => (
                  <span key={j} className={`w-1.5 h-1.5 rounded-full ${inMonth ? 'bg-primary' : 'bg-primary/30'}`} />
                ))}
              </span>
            </button>
          )
        })}
      </div>
    </div>
  )
}
