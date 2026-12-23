import { useRef, useState, useEffect } from 'react'
import { Button, Input, BottomSheet, MemberPicker, RepeatField, SheetTitle } from '@/components/ui'
import { EventWhenFields } from './event-when'
import type { CalendarEvent, EventCreate, EventUpdate } from '@/api/events'
import type { HouseholdMember } from '@/api/households'
import { addDaysISO } from '@/utils/dates'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface EditEventSheetProps {
  event: CalendarEvent | null
  open: boolean
  onClose: () => void
  onSubmit: (update: EventUpdate & { eventId: string }) => void
  onDelete: (eventId: string) => void
  /** The occurrence that was tapped, for a repeating event. */
  occurrenceStart?: Date
  /** Remove only that occurrence (ISO date). */
  onDeleteOccurrence?: (eventId: string, date: string) => void
  /** Change only that occurrence: it becomes an event of its own. */
  onSubmitOccurrence?: (eventId: string, date: string, replacement: EventCreate) => void
  isPending: boolean
  members: HouseholdMember[]
}

function padTime(n: number): string {
  return String(n).padStart(2, '0')
}

export function EditEventSheet({
  event,
  open,
  onClose,
  onSubmit,
  onDelete,
  occurrenceStart,
  onDeleteOccurrence,
  onSubmitOccurrence,
  isPending,
  members,
}: EditEventSheetProps) {
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [eventDate, setEventDate] = useState('')
  const [startTime, setStartTime] = useState('')
  const [endTime, setEndTime] = useState('')
  const [allDay, setAllDay] = useState(false)
  const [endDate, setEndDate] = useState('')
  const [recurrence, setRecurrence] = useState<string | null>(null)
  const [recurrenceInterval, setRecurrenceInterval] = useState(1)
  const [assignedTo, setAssignedTo] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [location, setLocation] = useState('')
  // For a repeating event: change every occurrence, or only the one that was tapped
  const [scope, setScope] = useState<'all' | 'one'>('all')
  const canScope = !!event?.recurrence_rule && !!occurrenceStart && !!onSubmitOccurrence
  const single = canScope && scope === 'one'
  const occurrenceISO = occurrenceStart
    ? `${occurrenceStart.getFullYear()}-${padTime(occurrenceStart.getMonth() + 1)}-${padTime(occurrenceStart.getDate())}`
    : ''

  const startTimeRef = useRef<HTMLInputElement>(null)
  const endTimeRef = useRef<HTMLInputElement>(null)

  useScrollLock(open)

  useEffect(() => {
    if (!event) return

    let start = new Date(event.start_time)
    let end = new Date(event.end_time)
    if (single && occurrenceStart) {
      // Same times, on the day that was tapped
      const span = end.getTime() - start.getTime()
      start = new Date(occurrenceStart)
      end = new Date(start.getTime() + span)
    }

    setTitle(event.title)
    setDescription(event.description ?? '')
    setEventDate(
      `${start.getFullYear()}-${padTime(start.getMonth() + 1)}-${padTime(start.getDate())}`
    )
    setStartTime(`${padTime(start.getHours())}:${padTime(start.getMinutes())}`)
    setEndTime(`${padTime(end.getHours())}:${padTime(end.getMinutes())}`)
    setAllDay(event.all_day ?? false)
    const endD = end
    setEndDate(`${endD.getFullYear()}-${padTime(endD.getMonth() + 1)}-${padTime(endD.getDate())}`)
    setRecurrence(event.recurrence_rule)
    setRecurrenceInterval(event.recurrence_interval ?? 1)
    setAssignedTo(event.assigned_to)
    setLocation(event.location ?? '')
    setConfirmDelete(false)
  }, [event, single, occurrenceStart])

  // Each time another event is opened, start from "all events"
  useEffect(() => setScope('all'), [event?.id])

  if (!event) return null

  function handleSubmit(e: React.FormEvent): void {
    e.preventDefault()
    if (!event || !title.trim()) return
    if (!allDay && (!startTime || !endTime)) return

    let start_time: string
    let end_time: string

    if (allDay) {
      start_time = `${eventDate}T00:00:00`
      end_time = `${endDate}T23:59:59`
    } else {
      // An end at or before the start means the event crosses midnight
      const endDateVal = endTime <= startTime ? addDaysISO(eventDate, 1) : eventDate
      start_time = `${eventDate}T${startTime}:00`
      end_time = `${endDateVal}T${endTime}:00`
    }

    if (single && onSubmitOccurrence) {
      onSubmitOccurrence(event.id, occurrenceISO, {
        title: title.trim(),
        description: description.trim() || undefined,
        start_time,
        end_time,
        all_day: allDay || undefined,
        location: location.trim() || undefined,
        assigned_to: assignedTo ?? undefined,
      })
      return
    }

    const update: EventUpdate & { eventId: string } = {
      eventId: event.id,
      title: title.trim(),
      description: description.trim() || null,
      start_time,
      end_time,
      all_day: allDay,
      location: location.trim() || null,
      assigned_to: assignedTo ?? null,
      recurrence_rule: recurrence,
      recurrence_interval: recurrence ? recurrenceInterval : undefined,
    }

    onSubmit(update)
  }

  function handleDeleteClick(): void {
    if (!event) return

    if (confirmDelete) {
      if (single && onDeleteOccurrence) onDeleteOccurrence(event.id, occurrenceISO)
      else onDelete(event.id)
    } else {
      setConfirmDelete(true)
    }
  }

  const canSubmit = title.trim() && (allDay || (startTime && endTime)) && !isPending

  return (
    <BottomSheet open={open} onClose={onClose}>
      <SheetTitle onClose={onClose}>Edit event</SheetTitle>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        {canScope && (
          <div className="flex gap-1 p-1 rounded-full bg-tint" role="tablist" aria-label="What to change">
            {([['one', 'This event'], ['all', 'All events']] as const).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={scope === key}
                onClick={() => { setScope(key); setConfirmDelete(false) }}
                className={`flex-1 py-1.5 rounded-full text-sm font-semibold transition-colors
                  ${scope === key ? 'bg-surface text-text' : 'text-text-muted'}`}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        <Input
          label="Event title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
        <Input
          label="Location"
          value={location}
          maxLength={300}
          onChange={(e) => setLocation(e.target.value)}
        />

        {/* Description — always visible for edit */}
        <div className="flex flex-col gap-1.5">
          <label className="text-sm font-bold text-text">Details</label>
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={3}
            className="px-4 py-3 rounded-[var(--radius-input)] border border-edge bg-surface text-text text-base placeholder:text-text-muted/50 transition-colors duration-200 resize-none"
            placeholder="Add a description..."
          />
        </div>

        <EventWhenFields
          allDay={allDay}
          onAllDay={setAllDay}
          date={eventDate}
          onDate={setEventDate}
          endDate={endDate}
          onEndDate={setEndDate}
        />

        {/* Start / End time pickers */}
        {!allDay && (
        <div>
          <label className="text-sm font-bold text-text mb-2 block">Time</label>
          <div className="flex gap-2">
            <label className="relative flex-1 px-4 py-2.5 rounded-xl border border-edge bg-surface text-text text-sm font-medium text-center transition-colors cursor-pointer">
              Start: {startTime || '--:--'}
              <input
                ref={startTimeRef}
                type="time"
                value={startTime}
                className="absolute inset-0 opacity-0 w-full h-full cursor-pointer text-base"
                onChange={(e) => {
                  if (e.target.value) setStartTime(e.target.value)
                }}
              />
            </label>
            <label className="relative flex-1 px-4 py-2.5 rounded-xl border border-edge bg-surface text-text text-sm font-medium text-center transition-colors cursor-pointer">
              End: {endTime || '--:--'}
              <input
                ref={endTimeRef}
                type="time"
                value={endTime}
                className="absolute inset-0 opacity-0 w-full h-full cursor-pointer text-base"
                onChange={(e) => {
                  if (e.target.value) setEndTime(e.target.value)
                }}
              />
            </label>
          </div>
        </div>
        )}

        {!single && (
          <RepeatField
            rule={recurrence}
            interval={recurrenceInterval}
            onChange={(rule, interval) => {
              setRecurrence(rule)
              setRecurrenceInterval(interval)
            }}
          />
        )}

        <MemberPicker label="Assign to" members={members} value={assignedTo} onChange={setAssignedTo} />

        {/* Recurring event note */}
        {event.recurrence_rule && (
          <p className="text-xs text-text-muted">
            {single
              ? 'Only this occurrence changes. It becomes an event of its own; the rest of the series stays.'
              : 'Changes apply to all occurrences of this recurring event.'}
          </p>
        )}

        {/* Action buttons */}
        <div className="flex gap-3">
          <Button type="submit" disabled={!canSubmit} className="flex-1">
            {isPending ? 'Saving...' : 'Save changes'}
          </Button>
          <Button
            type="button"
            variant={confirmDelete ? 'danger' : 'ghost'}
            onClick={handleDeleteClick}
            disabled={isPending}
          >
            {confirmDelete ? 'Confirm' : single ? 'Delete this one' : canScope ? 'Delete all' : 'Delete'}
          </Button>
        </div>
      </form>
    </BottomSheet>
  )
}
