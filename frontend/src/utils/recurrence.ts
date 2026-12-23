/**
 * The one recurrence engine for the frontend.
 *
 * A series is its anchor (the first occurrence) plus a rule and an interval.
 * Occurrence n is always computed from the anchor, never from the previous
 * occurrence, so a short month cannot shift the rest of the series:
 *
 *   monthly from 31 Jan  ->  31 Jan, 28 Feb, 31 Mar, 30 Apr, ...
 *   yearly  from 29 Feb  ->  29 Feb, 28 Feb, 28 Feb, 28 Feb, 29 Feb, ...
 *
 * "Monthly" means the same day of the month, clamped to the month's last day.
 * backend/app/services/recurrence.py implements the same rules; both are
 * checked against backend/tests/recurrence_vectors.json.
 */
import type { CalendarEvent } from '@/api/events'

export type RecurrenceRule = 'daily' | 'weekly' | 'monthly' | 'yearly'

export interface EventOccurrence {
  event: CalendarEvent
  occurrenceStart: Date
  occurrenceEnd: Date
}

/** A calendar date with no time or timezone attached. */
export interface Ymd {
  y: number
  m: number // 1-12
  d: number
}

// Safety net only: expansion is bounded by the requested range.
const MAX_OCCURRENCES_PER_SERIES = 5000
const MS_PER_DAY = 86_400_000

function daysInMonth(y: number, m: number): number {
  return new Date(y, m, 0).getDate()
}

/** Day number that ignores DST, for date arithmetic and comparison. */
function dayNumber({ y, m, d }: Ymd): number {
  return Math.round(Date.UTC(y, m - 1, d) / MS_PER_DAY)
}

function fromDayNumber(n: number): Ymd {
  const dt = new Date(n * MS_PER_DAY)
  return { y: dt.getUTCFullYear(), m: dt.getUTCMonth() + 1, d: dt.getUTCDate() }
}

function addMonths(anchor: Ymd, months: number): Ymd {
  const index = anchor.y * 12 + (anchor.m - 1) + months
  const y = Math.floor(index / 12)
  const m = (index % 12) + 1
  return { y, m, d: Math.min(anchor.d, daysInMonth(y, m)) }
}

export function ymdOf(date: Date): Ymd {
  return { y: date.getFullYear(), m: date.getMonth() + 1, d: date.getDate() }
}

export function ymdToISO({ y, m, d }: Ymd): string {
  return `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}

export function parseISODate(iso: string): Ymd {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return { y, m, d }
}

/** Date of the n-th occurrence (n = 0 is the anchor itself). */
export function occurrenceDate(anchor: Ymd, rule: string, interval: number, n: number): Ymd {
  const step = Math.max(1, interval || 1)
  switch (rule) {
    case 'daily':
      return fromDayNumber(dayNumber(anchor) + n * step)
    case 'weekly':
      return fromDayNumber(dayNumber(anchor) + n * step * 7)
    case 'monthly':
      return addMonths(anchor, n * step)
    case 'yearly':
      return addMonths(anchor, n * step * 12)
    default:
      throw new Error(`Unknown recurrence rule: ${rule}`)
  }
}

/**
 * Smallest n >= 0 whose occurrence falls on or after `target`. Jumps close
 * arithmetically, so a series that started years ago costs the same as one
 * that started yesterday.
 */
export function firstIndexOnOrAfter(anchor: Ymd, rule: string, interval: number, target: Ymd): number {
  const step = Math.max(1, interval || 1)
  const days = dayNumber(target) - dayNumber(anchor)
  if (days <= 0) return 0
  let n: number
  switch (rule) {
    case 'daily':
      n = Math.floor(days / step)
      break
    case 'weekly':
      n = Math.floor(days / (7 * step))
      break
    case 'monthly':
      n = Math.floor(((target.y - anchor.y) * 12 + target.m - anchor.m) / step)
      break
    case 'yearly':
      n = Math.floor((target.y - anchor.y) / step)
      break
    default:
      throw new Error(`Unknown recurrence rule: ${rule}`)
  }
  n = Math.max(0, n - 1)
  while (dayNumber(occurrenceDate(anchor, rule, step, n)) < dayNumber(target)) n++
  return n
}

export function expandRecurrences(
  events: CalendarEvent[],
  rangeStart: Date,
  rangeEnd: Date,
): EventOccurrence[] {
  const occurrences: EventOccurrence[] = []

  for (const event of events) {
    const start = new Date(event.start_time)
    const end = new Date(event.end_time)

    if (!event.recurrence_rule) {
      if (end >= rangeStart && start <= rangeEnd) {
        occurrences.push({ event, occurrenceStart: start, occurrenceEnd: end })
      }
      continue
    }

    const anchor = ymdOf(start)
    const interval = event.recurrence_interval || 1
    // Duration in whole calendar days plus the end's time of day, so an
    // occurrence on a DST change day still ends at the same wall-clock time.
    const spanDays = dayNumber(ymdOf(end)) - dayNumber(anchor)
    const lastDay = Math.min(
      dayNumber(ymdOf(rangeEnd)),
      event.recurrence_end ? dayNumber(parseISODate(event.recurrence_end)) : Infinity,
    )
    // An occurrence that started before the range can still overlap it
    const firstDay = fromDayNumber(dayNumber(ymdOf(rangeStart)) - spanDays)

    const excluded = event.excluded_dates?.length ? new Set(event.excluded_dates) : null
    let n = firstIndexOnOrAfter(anchor, event.recurrence_rule, interval, firstDay)
    for (let count = 0; count < MAX_OCCURRENCES_PER_SERIES; count++, n++) {
      const day = occurrenceDate(anchor, event.recurrence_rule, interval, n)
      if (dayNumber(day) > lastDay) break
      // A single occurrence that was removed from the series
      if (excluded?.has(ymdToISO(day))) continue
      const occurrenceStart = new Date(
        day.y, day.m - 1, day.d, start.getHours(), start.getMinutes(), start.getSeconds(),
      )
      const occurrenceEnd = new Date(
        day.y, day.m - 1, day.d + spanDays, end.getHours(), end.getMinutes(), end.getSeconds(),
      )
      if (occurrenceEnd >= rangeStart && occurrenceStart <= rangeEnd) {
        occurrences.push({ event, occurrenceStart, occurrenceEnd })
      }
    }
  }

  occurrences.sort((a, b) => a.occurrenceStart.getTime() - b.occurrenceStart.getTime())
  return occurrences
}

/**
 * The day a birthday is celebrated in a given year: 29 Feb falls on 28 Feb in
 * non-leap years instead of disappearing (or spilling into March).
 */
export function birthdayInYear(month: number, day: number, year: number): Date {
  return new Date(year, month - 1, Math.min(day, daysInMonth(year, month)))
}

/** Yearly day of remembrance: the anniversary of a passing (not the day itself). */
export function isPassingAnniversaryOn(deceasedOn: string, date: Date): boolean {
  const [y, m, d] = deceasedOn.split('-').map(Number)
  return date.getFullYear() > y && isBirthdayOn(m, d, date)
}

export function isBirthdayOn(month: number, day: number, date: Date): boolean {
  const celebrated = birthdayInYear(month, day, date.getFullYear())
  return celebrated.getMonth() === date.getMonth() && celebrated.getDate() === date.getDate()
}
