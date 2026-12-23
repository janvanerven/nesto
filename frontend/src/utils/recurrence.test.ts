import { describe, expect, it } from 'vitest'
import vectors from '../../../backend/tests/recurrence_vectors.json'
import type { CalendarEvent } from '@/api/events'
import {
  birthdayInYear,
  expandRecurrences,
  firstIndexOnOrAfter,
  isBirthdayOn,
  occurrenceDate,
  parseISODate,
  ymdToISO,
} from './recurrence'

function event(start: string, end: string, extra: Partial<CalendarEvent> = {}): CalendarEvent {
  return {
    id: 'e1',
    title: 'Test',
    start_time: start,
    end_time: end,
    recurrence_rule: null,
    recurrence_interval: 1,
    recurrence_end: null,
    ...extra,
  } as CalendarEvent
}

const local = (d: Date) =>
  `${ymdToISO({ y: d.getFullYear(), m: d.getMonth() + 1, d: d.getDate() })}T${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`

describe('shared vectors (same file the backend tests use)', () => {
  for (const c of vectors.cases) {
    it(c.name, () => {
      const anchor = parseISODate(c.anchor)
      const got = c.expect.map((_, n) => ymdToISO(occurrenceDate(anchor, c.rule, c.interval, n)))
      expect(got).toEqual(c.expect)
    })
  }
})

describe('firstIndexOnOrAfter', () => {
  it('is minimal for every rule', () => {
    const anchor = { y: 2024, m: 1, d: 31 }
    for (const [rule, interval] of [['daily', 1], ['daily', 3], ['weekly', 2], ['monthly', 1], ['monthly', 5], ['yearly', 1]] as const) {
      for (let offset = 0; offset < 900; offset += 7) {
        const t = new Date(Date.UTC(2024, 0, 31 + offset))
        const target = { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate() }
        const n = firstIndexOnOrAfter(anchor, rule, interval, target)
        expect(ymdToISO(occurrenceDate(anchor, rule, interval, n)) >= ymdToISO(target)).toBe(true)
        if (n > 0) expect(ymdToISO(occurrenceDate(anchor, rule, interval, n - 1)) < ymdToISO(target)).toBe(true)
      }
    }
  })
})

describe('expandRecurrences', () => {
  it('still shows a daily event that started years ago', () => {
    const got = expandRecurrences(
      [event('2020-01-01T08:00:00', '2020-01-01T08:30:00', { recurrence_rule: 'daily' })],
      new Date(2026, 11, 21), new Date(2026, 11, 23, 23, 59, 59),
    )
    expect(got.map((o) => local(o.occurrenceStart))).toEqual(['2026-12-21T08:00', '2026-12-22T08:00', '2026-12-23T08:00'])
  })

  it('monthly keeps the date, clamps to month end and keeps time and duration', () => {
    const got = expandRecurrences(
      [event('2027-01-31T18:00:00', '2027-01-31T19:30:00', { recurrence_rule: 'monthly' })],
      new Date(2027, 1, 1), new Date(2027, 3, 30, 23, 59, 59),
    )
    expect(got.map((o) => [local(o.occurrenceStart), local(o.occurrenceEnd)])).toEqual([
      ['2027-02-28T18:00', '2027-02-28T19:30'],
      ['2027-03-31T18:00', '2027-03-31T19:30'],
      ['2027-04-30T18:00', '2027-04-30T19:30'],
    ])
  })

  it('monthly on a Thursday the 15th stays on the 15th', () => {
    const got = expandRecurrences(
      [event('2026-01-15T10:00:00', '2026-01-15T11:00:00', { recurrence_rule: 'monthly' })],
      new Date(2026, 1, 1), new Date(2026, 4, 31),
    )
    expect(got.map((o) => o.occurrenceStart.getDate())).toEqual([15, 15, 15, 15])
  })

  it('all-day events end at 23:59 on the DST change day too', () => {
    // 28 March 2027 is the spring-forward day in Europe; the assertion holds in any zone
    const got = expandRecurrences(
      [event('2027-03-26T00:00:00', '2027-03-26T23:59:59', { recurrence_rule: 'daily', all_day: true })],
      new Date(2027, 2, 27), new Date(2027, 2, 29, 23, 59, 59),
    )
    for (const o of got) {
      expect(o.occurrenceEnd.getDate()).toBe(o.occurrenceStart.getDate())
      expect(o.occurrenceEnd.getHours()).toBe(23)
    }
    expect(got).toHaveLength(3)
  })

  it('includes an overnight occurrence that started the evening before', () => {
    const got = expandRecurrences(
      [event('2027-01-01T23:00:00', '2027-01-02T01:00:00', { recurrence_rule: 'weekly' })],
      new Date(2027, 0, 9, 0, 30), new Date(2027, 0, 9, 23, 59),
    )
    expect(got.map((o) => local(o.occurrenceStart))).toEqual(['2027-01-08T23:00'])
  })

  it('honours recurrence_end and passes one-off events through', () => {
    const got = expandRecurrences(
      [
        event('2027-01-05T10:00:00', '2027-01-05T11:00:00'),
        event('2027-01-01T10:00:00', '2027-01-01T11:00:00', { recurrence_rule: 'daily', recurrence_end: '2027-01-03' }),
      ],
      new Date(2027, 0, 1), new Date(2027, 0, 31),
    )
    expect(got.map((o) => o.occurrenceStart.getDate())).toEqual([1, 2, 3, 5])
  })

  it('yearly on 29 Feb shows on 28 Feb in non-leap years', () => {
    const got = expandRecurrences(
      [event('2028-02-29T09:00:00', '2028-02-29T10:00:00', { recurrence_rule: 'yearly' })],
      new Date(2029, 0, 1), new Date(2032, 11, 31),
    )
    expect(got.map((o) => local(o.occurrenceStart).slice(0, 10))).toEqual(['2029-02-28', '2030-02-28', '2031-02-28', '2032-02-29'])
  })
})

describe('birthdays', () => {
  it('29 Feb is celebrated on 28 Feb in non-leap years', () => {
    expect(birthdayInYear(2, 29, 2027).getDate()).toBe(28)
    expect(birthdayInYear(2, 29, 2028).getDate()).toBe(29)
    expect(isBirthdayOn(2, 29, new Date(2027, 1, 28))).toBe(true)
    expect(isBirthdayOn(2, 29, new Date(2027, 2, 1))).toBe(false)
    expect(isBirthdayOn(2, 29, new Date(2028, 1, 28))).toBe(false)
  })
})
