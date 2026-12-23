import { describe, expect, it } from 'vitest'
import { expandRecurrences } from './recurrence'
import type { CalendarEvent } from '@/api/events'

describe('removed occurrences', () => {
  it('are skipped when a series is expanded', () => {
    const event = {
      id: 'e1', title: 'Swim', start_time: '2026-12-21T17:00:00', end_time: '2026-12-21T18:00:00',
      all_day: false, recurrence_rule: 'weekly', recurrence_interval: 1, recurrence_end: null,
      excluded_dates: ['2026-12-28'],
    } as unknown as CalendarEvent
    const days = expandRecurrences([event], new Date(2026, 11, 1), new Date(2027, 0, 10))
      .map((o) => `${o.occurrenceStart.getMonth() + 1}/${o.occurrenceStart.getDate()}`)
    expect(days).toEqual(['12/21', '1/4'])
  })
})
