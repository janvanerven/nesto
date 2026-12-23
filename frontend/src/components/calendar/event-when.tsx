import { ChoiceChips, DateField } from '@/components/ui'

const EVENT_TYPES = [
  { value: 'timed', label: 'Timed' },
  { value: 'allday', label: 'All day' },
] as const

/** Timed or all day, the date, and the last day of an all-day event. */
export function EventWhenFields({ allDay, onAllDay, date, onDate, endDate, onEndDate }: Readonly<{
  allDay: boolean
  onAllDay: (allDay: boolean) => void
  date: string
  onDate: (date: string) => void
  endDate: string
  onEndDate: (date: string) => void
}>) {
  return (
    <>
      <ChoiceChips
        label="Type"
        options={EVENT_TYPES}
        value={allDay ? 'allday' : 'timed'}
        onChange={(v) => onAllDay(v === 'allday')}
      />
      <DateField label="Date" value={date} onChange={(v) => { if (v) onDate(v) }} />
      {allDay && (
        <DateField label="End date" value={endDate} min={date} onChange={(v) => { if (v) onEndDate(v) }} />
      )}
    </>
  )
}
