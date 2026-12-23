import { useQuery, type QueryKey } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'
import { currentUserId, defineOffline, newId, patchCached, useOfflineMutation } from '@/offline/define'

export interface CalendarEvent {
  id: string
  household_id: string
  title: string
  description: string | null
  start_time: string
  end_time: string
  all_day: boolean
  assigned_to: string | null
  created_by: string
  recurrence_rule: string | null
  recurrence_interval: number
  recurrence_end: string | null
  location?: string | null
  /** ISO dates of single occurrences removed from a repeating event. */
  excluded_dates?: string[]
  created_at: string
  updated_at: string
  comment_count?: number
}

export interface EventCreate {
  /** Chosen by the app so a create that is sent twice stays one event. */
  id?: string
  title: string
  description?: string
  start_time: string
  end_time: string
  all_day?: boolean
  location?: string
  assigned_to?: string
  recurrence_rule?: string
  recurrence_interval?: number
  recurrence_end?: string
}

/** `null` clears a field; leaving it out keeps the stored value. */
export interface EventUpdate {
  title?: string
  description?: string | null
  start_time?: string
  end_time?: string
  all_day?: boolean
  location?: string | null
  assigned_to?: string | null
  recurrence_rule?: string | null
  recurrence_interval?: number
  recurrence_end?: string | null
}

export function useEvents(householdId: string, start: string, end: string) {
  return useQuery({
    queryKey: ['events', householdId, start, end],
    queryFn: () =>
      apiFetch<CalendarEvent[]>(
        `/households/${householdId}/events?start=${start}&end=${end}`
      ),
    enabled: !!householdId && hasToken(),
  })
}

/** Could this event show up in the date range a cached query covers? */
function inRange(event: CalendarEvent, key: QueryKey): boolean {
  const [, , start, end] = key as [string, string, string | undefined, string | undefined]
  if (!start || !end) return true
  if (event.start_time.slice(0, 10) > end) return false
  if (event.recurrence_rule) {
    return !event.recurrence_end || event.recurrence_end >= start
  }
  return event.end_time.slice(0, 10) >= start
}

function placeEvent(qc: Parameters<typeof patchCached>[0], householdId: string, event: CalendarEvent) {
  patchCached<CalendarEvent>(qc, ['events', householdId], (rows, key) => {
    const others = rows.filter((e) => e.id !== event.id)
    return inRange(event, key) ? [...others, event] : others
  })
}

const createEvent = defineOffline<{ householdId: string; event: EventCreate & { id: string } }, CalendarEvent>({
  name: 'event.create',
  request: ({ householdId, event }) => ({ method: 'POST', path: `/households/${householdId}/events`, body: event }),
  provisional: (qc, { householdId, event }) => {
    const now = new Date().toISOString()
    return {
      household_id: householdId,
      description: null,
      all_day: false,
      assigned_to: null,
      created_by: currentUserId(qc),
      recurrence_rule: null,
      recurrence_interval: 1,
      recurrence_end: null,
      location: null,
      excluded_dates: [],
      created_at: now,
      updated_at: now,
      comment_count: 0,
      ...event,
    }
  },
  apply: (qc, v) => placeEvent(qc, v.householdId, createEvent.provisional!(qc, v)),
  touches: ({ householdId }) => [['events', householdId]],
})

const updateEvent = defineOffline<{ householdId: string; eventId: string; update: EventUpdate }, CalendarEvent>({
  name: 'event.update',
  request: ({ householdId, eventId, update }) => ({
    method: 'PATCH', path: `/households/${householdId}/events/${eventId}`, body: update,
  }),
  apply: (qc, { householdId, eventId, update }) => {
    let current: CalendarEvent | undefined
    for (const [, rows] of qc.getQueriesData<CalendarEvent[]>({ queryKey: ['events', householdId] })) {
      current = Array.isArray(rows) ? rows.find((e) => e.id === eventId) : undefined
      if (current) break
    }
    if (current) placeEvent(qc, householdId, { ...current, ...update } as CalendarEvent)
  },
  touches: ({ householdId }) => [['events', householdId]],
})

function findEvent(qc: Parameters<typeof patchCached>[0], householdId: string, eventId: string) {
  for (const [, rows] of qc.getQueriesData<CalendarEvent[]>({ queryKey: ['events', householdId] })) {
    const found = Array.isArray(rows) ? rows.find((e) => e.id === eventId) : undefined
    if (found) return found
  }
  return undefined
}

/** Remove one occurrence of a repeating event; the rest of the series stays. */
const excludeOccurrence = defineOffline<{ householdId: string; eventId: string; date: string }, CalendarEvent>({
  name: 'event.exclude',
  request: ({ householdId, eventId, date }) => ({
    method: 'POST', path: `/households/${householdId}/events/${eventId}/exclude`, body: { date },
  }),
  apply: (qc, { householdId, eventId, date }) => {
    const current = findEvent(qc, householdId, eventId)
    if (!current) return
    const excluded = new Set(current.excluded_dates ?? [])
    excluded.add(date)
    placeEvent(qc, householdId, { ...current, excluded_dates: [...excluded].sort((a, b) => a.localeCompare(b)) })
  },
  touches: ({ householdId }) => [['events', householdId]],
})

const deleteEvent = defineOffline<{ householdId: string; eventId: string }, void>({
  name: 'event.delete',
  request: ({ householdId, eventId }) => ({ method: 'DELETE', path: `/households/${householdId}/events/${eventId}` }),
  apply: (qc, { householdId, eventId }) =>
    patchCached<CalendarEvent>(qc, ['events', householdId], (rows) => rows.filter((e) => e.id !== eventId)),
  touches: ({ householdId }) => [['events', householdId]],
})

export function useCreateEvent(householdId: string) {
  return useOfflineMutation(createEvent, (event: EventCreate) => ({
    householdId,
    event: { ...event, id: event.id ?? newId() },
  }))
}

export function useUpdateEvent(householdId: string) {
  return useOfflineMutation(updateEvent, ({ eventId, ...update }: EventUpdate & { eventId: string }) => ({
    householdId, eventId, update,
  }))
}

export function useDeleteEvent(householdId: string) {
  return useOfflineMutation(deleteEvent, (eventId: string) => ({ householdId, eventId }))
}

export function useExcludeOccurrence(householdId: string) {
  return useOfflineMutation(excludeOccurrence, ({ eventId, date }: { eventId: string; date: string }) => ({
    householdId, eventId, date,
  }))
}
