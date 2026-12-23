import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { useEffect, useState, useMemo } from 'react'
import { calendarWindow, formatDateISO, isSameDay, mondayOf } from '@/utils/dates'
import { AnimatePresence, motion } from 'framer-motion'
import { useHouseholds, useHouseholdMembers } from '@/api/households'
import { useEvents, useCreateEvent, useUpdateEvent, useDeleteEvent, useExcludeOccurrence } from '@/api/events'
import type { CalendarEvent } from '@/api/events'
import { CommentsSheet } from '@/components/comments/comments-sheet'
import { useExternalEvents } from '@/api/calendar-sync'
import type { ExternalEventOccurrence } from '@/api/calendar-sync'
import { expandRecurrences, isBirthdayOn, isPassingAnniversaryOn } from '@/utils/recurrence'
import type { EventOccurrence } from '@/utils/recurrence'
import { MonthGrid, monthGridStart } from '@/components/calendar/month-grid'
import { WeekStrip } from '@/components/calendar/week-strip'
import { EventCard } from '@/components/calendar/event-card'
import { ExternalEventCard } from '@/components/calendar/external-event-card'
import { CreateEventSheet } from '@/components/calendar/create-event-sheet'
import { EditEventSheet } from '@/components/calendar/edit-event-sheet'
import { useBirthdays, useUpdateBirthday, useDeleteBirthday } from '@/api/birthdays'
import type { Birthday } from '@/api/birthdays'
import { CalendarBirthdayCard } from '@/components/calendar/birthday-card'
import { EditBirthdaySheet } from '@/components/birthdays/edit-birthday-sheet'
import { Fab, Card } from '@/components/ui'

export const Route = createFileRoute('/calendar')({
  component: CalendarPage,
  // /calendar?date=2027-01-05 opens on that day (used by search results)
  validateSearch: (search: Record<string, unknown>): { date?: string } =>
    typeof search.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(search.date) ? { date: search.date } : {},
})

function CalendarPage() {
  const auth = useAuth()
  const { data: households } = useHouseholds()

  if (!auth.user) return <Navigate to="/login" />
  if (!households?.length) return <Navigate to="/onboarding" />

  return <CalendarContent householdId={households[0].id} />
}

function formatSelectedLabel(date: Date): string {
  return date.toLocaleDateString('en', {
    weekday: 'long',
    month: 'short',
    day: 'numeric',
  })
}

type View = 'week' | 'month' | 'agenda'
const VIEWS: { key: View; label: string }[] = [
  { key: 'week', label: 'Week' },
  { key: 'month', label: 'Month' },
  { key: 'agenda', label: 'Agenda' },
]
const VIEW_KEY = 'nesto-calendar-view'
const AGENDA_DAYS = 30

type DayItem =
  | { type: 'native'; occurrence: EventOccurrence }
  | { type: 'external'; occurrence: ExternalEventOccurrence; occurrenceStart: Date; occurrenceEnd: Date }
  | { type: 'birthday'; birthday: Birthday; passing?: boolean }

function addDays(d: Date, n: number): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)
}

function CalendarContent({ householdId }: { householdId: string }) {
  const { date: dateParam } = Route.useSearch()
  const today = useMemo(() => {
    const t = new Date()
    t.setHours(0, 0, 0, 0)
    return t
  }, [])
  const initial = useMemo(() => (dateParam ? new Date(`${dateParam}T00:00:00`) : today), [dateParam, today])

  const [view, setViewState] = useState<View>(() => {
    const saved = localStorage.getItem(VIEW_KEY)
    return saved === 'month' || saved === 'agenda' ? saved : 'week'
  })
  const [selectedDate, setSelectedDate] = useState<Date>(initial)
  const [weekStart, setWeekStart] = useState<Date>(() => mondayOf(initial))
  const [showCreate, setShowCreate] = useState(false)
  const [editing, setEditing] = useState<EventOccurrence | null>(null)
  const [commentingEvent, setCommentingEvent] = useState<CalendarEvent | null>(null)

  // Arriving with another ?date= while the page is already open
  useEffect(() => {
    setSelectedDate(initial)
    setWeekStart(mondayOf(initial))
  }, [initial])

  function setView(next: View) {
    localStorage.setItem(VIEW_KEY, next)
    setViewState(next)
  }

  function selectDate(date: Date) {
    setSelectedDate(date)
    setWeekStart(mondayOf(date))
  }

  // What the current view shows, and so what has to be loaded
  const [viewStart, viewEnd] = useMemo((): [Date, Date] => {
    if (view === 'month') {
      const start = monthGridStart(selectedDate)
      return [start, addDays(start, 42)]
    }
    if (view === 'agenda') return [selectedDate, addDays(selectedDate, AGENDA_DAYS)]
    return [weekStart, addDays(weekStart, 7)]
  }, [view, selectedDate, weekStart])

  const [fetchStart, fetchEnd] = useMemo(
    () => (view === 'week' ? calendarWindow(weekStart) : [formatDateISO(viewStart), formatDateISO(viewEnd)]),
    [view, weekStart, viewStart, viewEnd],
  )

  const { data: events = [], isLoading } = useEvents(householdId, fetchStart, fetchEnd)
  const { data: externalEvents = [] } = useExternalEvents(householdId, fetchStart, fetchEnd)
  const { data: members = [] } = useHouseholdMembers(householdId)
  const { data: allBirthdays = [] } = useBirthdays(householdId)
  const updateBirthdayMutation = useUpdateBirthday(householdId)
  const deleteBirthdayMutation = useDeleteBirthday(householdId)
  const [editBirthday, setEditBirthday] = useState<Birthday | null>(null)
  const createMutation = useCreateEvent(householdId)
  const updateMutation = useUpdateEvent(householdId)
  const deleteMutation = useDeleteEvent(householdId)
  const excludeMutation = useExcludeOccurrence(householdId)

  const occurrences = useMemo(
    () => expandRecurrences(events, viewStart, viewEnd),
    [events, viewStart, viewEnd],
  )

  /** Everything on one day: own events, synced calendars and birthdays. */
  const itemsFor = useMemo(() => {
    return (date: Date): DayItem[] => {
      const dayStart = new Date(date)
      dayStart.setHours(0, 0, 0, 0)
      const dayEnd = new Date(date)
      dayEnd.setHours(23, 59, 59, 999)

      const native: DayItem[] = occurrences
        .filter((occ) => occ.occurrenceStart <= dayEnd && occ.occurrenceEnd >= dayStart)
        .map((occurrence) => ({ type: 'native' as const, occurrence }))
      const external: DayItem[] = externalEvents
        .filter((e) => new Date(e.start_time) <= dayEnd && new Date(e.end_time) >= dayStart)
        .map((e) => ({
          type: 'external' as const,
          occurrence: e,
          occurrenceStart: new Date(e.start_time),
          occurrenceEnd: new Date(e.end_time),
        }))
      const birthdays: DayItem[] = allBirthdays
        .filter((b) => isBirthdayOn(b.birth_month, b.birth_day, date))
        .map((birthday): DayItem => ({ type: 'birthday', birthday }))
        .concat(
          allBirthdays
            .filter((b) => b.deceased_on && isPassingAnniversaryOn(b.deceased_on, date))
            .map((birthday): DayItem => ({ type: 'birthday', birthday, passing: true })),
        )

      const allDay = (i: DayItem) =>
        i.type === 'birthday' ? 0 : i.type === 'native' ? (i.occurrence.event.all_day ? 0 : 1) : (i.occurrence.all_day ? 0 : 1)
      const start = (i: DayItem) =>
        i.type === 'native' ? i.occurrence.occurrenceStart.getTime() : i.type === 'external' ? i.occurrenceStart.getTime() : 0
      // All-day first, then by start time
      return [...native, ...external, ...birthdays].sort((a, b) => allDay(a) - allDay(b) || start(a) - start(b))
    }
  }, [occurrences, externalEvents, allBirthdays])

  const dayItems = useMemo(() => itemsFor(selectedDate), [itemsFor, selectedDate])

  const agenda = useMemo(() => {
    if (view !== 'agenda') return []
    return Array.from({ length: AGENDA_DAYS }, (_, i) => addDays(selectedDate, i))
      .map((date) => ({ date, items: itemsFor(date) }))
      .filter((day) => day.items.length > 0)
  }, [view, selectedDate, itemsFor])

  // Dots under the days: own events plus synced calendars and birthdays
  const allOccurrences = useMemo(() => {
    const externalOccs = externalEvents.map((e) => ({
      event: { id: e.id, all_day: e.all_day } as any,
      occurrenceStart: new Date(e.start_time),
      occurrenceEnd: new Date(e.end_time),
    }))
    const birthdayOccs: typeof externalOccs = []
    for (let d = viewStart; d < viewEnd; d = addDays(d, 1)) {
      for (const b of allBirthdays) {
        if (isBirthdayOn(b.birth_month, b.birth_day, d) || (b.deceased_on && isPassingAnniversaryOn(b.deceased_on, d))) {
          birthdayOccs.push({ event: { id: `birthday-${b.id}`, all_day: true } as any, occurrenceStart: d, occurrenceEnd: d })
        }
      }
    }
    return [...occurrences, ...externalOccs, ...birthdayOccs]
  }, [occurrences, externalEvents, allBirthdays, viewStart, viewEnd])

  function navigateWeek(direction: -1 | 1): void {
    // Keep the selected day inside the visible week (same weekday), so the
    // heading, the list and the "+" button all refer to a day you can see.
    setWeekStart((d) => addDays(d, direction * 7))
    setSelectedDate((d) => addDays(d, direction * 7))
  }

  function navigateMonth(direction: -1 | 1): void {
    // Same day next month, clamped (31 Jan -> 28 Feb)
    const target = new Date(selectedDate.getFullYear(), selectedDate.getMonth() + direction, 1)
    const last = new Date(target.getFullYear(), target.getMonth() + 1, 0).getDate()
    target.setDate(Math.min(selectedDate.getDate(), last))
    selectDate(target)
  }

  function jumpToDate(date: Date): void {
    // Find the first Monday on or after the given date so the
    // week-strip month label matches the target month
    const d = new Date(date)
    d.setHours(0, 0, 0, 0)
    while (d.getDay() !== 1) d.setDate(d.getDate() + 1)
    setWeekStart(d)
    setSelectedDate(d)
  }

  function renderItem(item: DayItem, date: Date, i: number) {
    const key = item.type === 'native'
      ? `${item.occurrence.event.id}-${item.occurrence.occurrenceStart.toISOString()}`
      : item.type === 'birthday'
      ? `birthday-${item.birthday.id}${item.passing ? '-passing' : ''}`
      : `ext-${item.occurrence.id}`
    return (
      <motion.div
        key={key}
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, x: -200 }}
        transition={{ delay: Math.min(i, 6) * 0.05 }}
      >
        {item.type === 'native' ? (
          <EventCard
            occurrence={item.occurrence}
            members={members}
            commentCount={item.occurrence.event.comment_count ?? 0}
            onClick={() => setEditing(item.occurrence)}
            onComments={() => setCommentingEvent(item.occurrence.event)}
          />
        ) : item.type === 'birthday' ? (
          <CalendarBirthdayCard birthday={item.birthday} date={date} passing={item.passing} onClick={() => setEditBirthday(item.birthday)} />
        ) : (
          <ExternalEventCard
            occurrence={item.occurrence}
            occurrenceStart={item.occurrenceStart}
            occurrenceEnd={item.occurrenceEnd}
          />
        )}
      </motion.div>
    )
  }

  const selectedLabel = formatSelectedLabel(selectedDate)
  const onToday = isSameDay(selectedDate, today)

  return (
    <div className="pb-4">
      <div className="flex items-center justify-between mt-2 mb-3">
        <h1 className="text-2xl font-extrabold text-text">Calendar</h1>
        <button
          onClick={() => selectDate(today)}
          disabled={onToday}
          className="px-3 py-1.5 rounded-full text-sm font-semibold text-primary bg-primary/10 disabled:opacity-40"
        >
          Today
        </button>
      </div>

      <div className="flex gap-1 p-1 mb-4 rounded-full bg-text/5" role="tablist" aria-label="Calendar view">
        {VIEWS.map((v) => (
          <button
            key={v.key}
            role="tab"
            aria-selected={view === v.key}
            onClick={() => setView(v.key)}
            className={`flex-1 py-1.5 rounded-full text-sm font-semibold transition-colors
              ${view === v.key ? 'bg-surface text-text shadow-sm' : 'text-text-muted'}`}
          >
            {v.label}
          </button>
        ))}
      </div>

      {view === 'week' && (
        <Card className="mb-4">
          <WeekStrip
            weekStart={weekStart}
            selectedDate={selectedDate}
            onSelectDate={setSelectedDate}
            onNavigate={navigateWeek}
            onJumpToDate={jumpToDate}
            occurrences={allOccurrences}
          />
        </Card>
      )}
      {view === 'month' && (
        <Card className="mb-4">
          <MonthGrid
            month={selectedDate}
            selectedDate={selectedDate}
            onSelectDate={selectDate}
            onNavigate={navigateMonth}
            occurrences={allOccurrences}
          />
        </Card>
      )}

      {view === 'agenda' ? (
        isLoading ? (
          <div className="h-20 bg-surface rounded-[var(--radius-card)] animate-pulse" />
        ) : agenda.length === 0 ? (
          <Card className="text-center py-8">
            <p className="font-semibold text-text">Nothing planned</p>
            <p className="text-sm text-text-muted mt-1">
              No events in the {AGENDA_DAYS} days from {selectedLabel.toLowerCase()}.
            </p>
          </Card>
        ) : (
          <div className="space-y-5">
            {agenda.map(({ date, items }) => (
              <section key={date.getTime()}>
                <h2 className={`text-sm font-bold mb-2 ${isSameDay(date, today) ? 'text-primary' : 'text-text-muted'}`}>
                  {formatSelectedLabel(date)}
                </h2>
                <div className="space-y-3">{items.map((item, i) => renderItem(item, date, i))}</div>
              </section>
            ))}
          </div>
        )
      ) : (
        <>
          <h2 className="text-lg font-bold text-text mb-3">{selectedLabel}</h2>
          {isLoading ? (
            <div className="space-y-3">
              {[1, 2].map((i) => (
                <div key={i} className="h-20 bg-surface rounded-[var(--radius-card)] animate-pulse" />
              ))}
            </div>
          ) : dayItems.length === 0 ? (
            <Card className="text-center py-8">
              <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" className="mx-auto mb-3 text-text-muted/40">
                <rect x="3" y="4" width="18" height="18" rx="2" />
                <path d="M16 2v4" /><path d="M8 2v4" /><path d="M3 10h18" />
              </svg>
              <p className="font-semibold text-text">No events</p>
              <p className="text-sm text-text-muted mt-1">Tap + to add an event.</p>
            </Card>
          ) : (
            <motion.div className="space-y-3">
              <AnimatePresence>{dayItems.map((item, i) => renderItem(item, selectedDate, i))}</AnimatePresence>
            </motion.div>
          )}
        </>
      )}

      <Fab pulse={view !== 'agenda' && dayItems.length === 0} onClick={() => setShowCreate(true)}>
        +
      </Fab>

      <CreateEventSheet
        open={showCreate}
        onClose={() => setShowCreate(false)}
        onSubmit={async (event) => {
          await createMutation.mutateAsync(event)
          setShowCreate(false)
        }}
        isPending={createMutation.isPending}
        members={members}
        defaultDate={selectedDate}
      />

      <EditEventSheet
        event={editing?.event ?? null}
        occurrenceStart={editing?.occurrenceStart}
        open={editing !== null}
        onClose={() => setEditing(null)}
        onSubmit={async (update) => {
          await updateMutation.mutateAsync(update)
          setEditing(null)
        }}
        onDelete={async (eventId) => {
          await deleteMutation.undoable(eventId, `Deleted: ${editing?.event.title ?? 'event'}`)
          setEditing(null)
        }}
        onDeleteOccurrence={async (eventId, date) => {
          await excludeMutation.undoable({ eventId, date }, `Removed this occurrence of ${editing?.event.title ?? 'the event'}`)
          setEditing(null)
        }}
        onSubmitOccurrence={async (eventId, date, replacement) => {
          // This one occurrence leaves the series and becomes an event of its own
          await excludeMutation.mutateAsync({ eventId, date })
          await createMutation.mutateAsync(replacement)
          setEditing(null)
        }}
        isPending={updateMutation.isPending || deleteMutation.isPending}
        members={members}
      />

      <EditBirthdaySheet
        birthday={editBirthday}
        open={editBirthday !== null}
        onClose={() => setEditBirthday(null)}
        onSubmit={async (update) => {
          await updateBirthdayMutation.mutateAsync(update)
          setEditBirthday(null)
        }}
        onDelete={async (birthdayId) => {
          await deleteBirthdayMutation.mutateAsync(birthdayId)
          setEditBirthday(null)
        }}
        isPending={updateBirthdayMutation.isPending || deleteBirthdayMutation.isPending}
      />

      <CommentsSheet
        isOpen={!!commentingEvent}
        onClose={() => setCommentingEvent(null)}
        householdId={householdId}
        entityType="event"
        entityId={commentingEvent?.id ?? ''}
        entityTitle={commentingEvent?.title ?? ''}
      />
    </div>
  )
}
