import { afterSubmit } from '@/utils/submit'
import { useEffect, useRef, useState } from 'react'
import { Button, Input, BottomSheet, MemberPicker, RepeatField, SheetTitle } from '@/components/ui'
import { EventWhenFields } from './event-when'
import type { EventCreate } from '@/api/events'
import type { HouseholdMember } from '@/api/households'
import { addDaysISO, formatDateISO } from '@/utils/dates'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface CreateEventSheetProps {
  open: boolean
  onClose: () => void
  onSubmit: (event: EventCreate) => void | Promise<unknown>
  isPending: boolean
  members: HouseholdMember[]
  defaultDate: Date
  /** Prefill applied when the sheet opens; changes while open are ignored. */
  initialValues?: Partial<EventCreate>
}

const TIME_PRESETS = [
  { label: 'Morning', value: '09:00' },
  { label: 'Afternoon', value: '13:00' },
  { label: 'Evening', value: '18:00' },
] as const

const DURATION_PRESETS = [
  { label: '30 min', minutes: 30 },
  { label: '1 hour', minutes: 60 },
  { label: '2 hours', minutes: 120 },
] as const

function addMinutes(timeStr: string, minutes: number): string {
  const [h, m] = timeStr.split(':').map(Number)
  const total = h * 60 + m + minutes
  const newH = Math.floor(total / 60) % 24
  const newM = total % 60
  return `${String(newH).padStart(2, '0')}:${String(newM).padStart(2, '0')}`
}

/** Split a naive local 'YYYY-MM-DDTHH:MM[:SS]' into date and 'HH:MM'. */
function splitDateTime(value: string | undefined): { date: string; time: string } | null {
  const m = value ? /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(value) : null
  return m ? { date: m[1], time: m[2] } : null
}

export function CreateEventSheet({
  open,
  onClose,
  onSubmit,
  isPending,
  members,
  defaultDate,
  initialValues,
}: CreateEventSheetProps) {
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [showDetails, setShowDetails] = useState(false)
  const [eventDate, setEventDate] = useState(formatDateISO(defaultDate))
  const [startTime, setStartTime] = useState<string | null>(null)
  const [customStart, setCustomStart] = useState(false)
  const [durationMinutes, setDurationMinutes] = useState<number | null>(60)
  const [customDuration, setCustomDuration] = useState(false)
  const [customEndTime, setCustomEndTime] = useState('')
  const [recurrence, setRecurrence] = useState<string | null>(null)
  const [recurrenceInterval, setRecurrenceInterval] = useState(1)
  const [assignedTo, setAssignedTo] = useState<string | null>(null)
  const [allDay, setAllDay] = useState(false)
  const [endDate, setEndDate] = useState(formatDateISO(defaultDate))
  // EventCreate fields this sheet doesn't render; carried through to onSubmit
  const [recurrenceEnd, setRecurrenceEnd] = useState<string | undefined>(undefined)
  const [location, setLocation] = useState('')

  const titleRef = useRef<HTMLInputElement>(null)
  const timeInputRef = useRef<HTMLInputElement>(null)
  const endTimeInputRef = useRef<HTMLInputElement>(null)

  useScrollLock(open)

  function resetForm(): void {
    setTitle('')
    setDescription('')
    setShowDetails(false)
    setLocation('')
    setEventDate(formatDateISO(defaultDate))
    setStartTime(null)
    setCustomStart(false)
    setDurationMinutes(60)
    setCustomDuration(false)
    setCustomEndTime('')
    setRecurrence(null)
    setRecurrenceInterval(1)
    setAssignedTo(null)
    setAllDay(false)
    setEndDate(formatDateISO(defaultDate))
    setRecurrenceEnd(undefined)
  }

  function applyInitialValues(values: Partial<EventCreate>): void {
    resetForm()
    const start = splitDateTime(values.start_time)
    const end = splitDateTime(values.end_time)
    const description = values.description ?? ''
    setTitle(values.title ?? '')
    setDescription(description)
    setShowDetails(description !== '')
    setAssignedTo(values.assigned_to || null)
    if (values.recurrence_rule) {
      setRecurrence(values.recurrence_rule)
      const interval = values.recurrence_interval
      setRecurrenceInterval(interval !== undefined && Number.isInteger(interval) && interval >= 1 ? interval : 1)
    }
    if (values.recurrence_end != null) setRecurrenceEnd(values.recurrence_end)
    if (start) {
      setEventDate(start.date)
      setEndDate(start.date)
    }
    if (values.all_day) {
      setAllDay(true)
      if (end) setEndDate(end.date)
    } else if (start) {
      // Custom start + custom end so an arbitrary range round-trips
      setStartTime(start.time)
      setCustomStart(true)
      if (end) {
        setCustomEndTime(end.time)
        setCustomDuration(true)
        setDurationMinutes(null)
      }
    }
  }

  // Reset form when sheet opens (handles reopening with different defaultDate),
  // or prefill it from initialValues when given
  useEffect(() => {
    if (!open) return
    if (initialValues) applyInitialValues(initialValues)
    else resetForm()
  }, [open])

  // Keep endDate >= eventDate
  useEffect(() => {
    if (endDate < eventDate) setEndDate(eventDate)
  }, [eventDate])

  function handleSubmit(e: React.FormEvent): void {
    e.preventDefault()
    if (!title.trim()) return
    if (!allDay && !startTime) return

    let start_time: string
    let end_time: string

    if (allDay) {
      start_time = `${eventDate}T00:00:00`
      end_time = `${endDate}T23:59:59`
    } else {
      let endTimeVal: string
      if (customDuration && customEndTime) {
        endTimeVal = customEndTime
      } else {
        endTimeVal = addMinutes(startTime!, durationMinutes ?? 60)
      }
      // An end at or before the start means the event crosses midnight
      const endDateVal = endTimeVal <= startTime! ? addDaysISO(eventDate, 1) : eventDate
      start_time = `${eventDate}T${startTime}:00`
      end_time = `${endDateVal}T${endTimeVal}:00`
    }

    const event: EventCreate = {
      title: title.trim(),
      start_time,
      end_time,
      all_day: allDay || undefined,
    }

    if (description.trim()) event.description = description.trim()
    if (location.trim()) event.location = location.trim()
    if (assignedTo) event.assigned_to = assignedTo
    if (recurrence) {
      event.recurrence_rule = recurrence
      event.recurrence_interval = recurrenceInterval
      if (recurrenceEnd !== undefined) event.recurrence_end = recurrenceEnd
    }

    afterSubmit(onSubmit(event), resetForm)
  }

  const isPresetTime = TIME_PRESETS.some((p) => p.value === startTime)
  const canSubmit = title.trim() && (allDay || startTime) && !isPending

  return (
    <BottomSheet open={open} onClose={onClose} onOpened={() => titleRef.current?.focus()}>
      <SheetTitle>New event</SheetTitle>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Input
          ref={titleRef}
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

        {/* Collapsible description */}
        {!showDetails ? (
          <button
            type="button"
            onClick={() => setShowDetails(true)}
            className="text-sm text-primary font-medium text-left"
          >
            Add details...
          </button>
        ) : (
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
        )}

        <EventWhenFields
          allDay={allDay}
          onAllDay={setAllDay}
          date={eventDate}
          onDate={setEventDate}
          endDate={endDate}
          onEndDate={setEndDate}
        />

        {/* Start time quick-pick */}
        {!allDay && (
        <div>
          <label className="text-sm font-bold text-text mb-2 block">
            Start time
          </label>
          <div className="flex gap-2 flex-wrap relative">
            {TIME_PRESETS.map((preset) => (
              <button
                key={preset.value}
                type="button"
                onClick={() => {
                  setStartTime(preset.value)
                  setCustomStart(false)
                }}
                className={`
                  px-3 py-1.5 rounded-md text-sm font-medium transition-colors
                  ${startTime === preset.value && !customStart
                    ? 'bg-primary text-on-primary'
                    : 'bg-surface text-text outline outline-1 -outline-offset-1 outline-edge'
                  }
                `}
              >
                {preset.label}
              </button>
            ))}
            <label
              className={`
                relative px-3 py-1.5 rounded-md text-sm font-medium transition-colors cursor-pointer
                ${customStart || (startTime && !isPresetTime)
                  ? 'bg-primary text-on-primary'
                  : 'bg-surface text-text outline outline-1 -outline-offset-1 outline-edge'
                }
              `}
            >
              {customStart || (startTime && !isPresetTime) ? startTime : 'Custom'}
              <input
                ref={timeInputRef}
                type="time"
                value={startTime ?? ''}
                className="absolute inset-0 opacity-0 w-full h-full cursor-pointer text-base"
                onChange={(e) => {
                  if (e.target.value) {
                    setStartTime(e.target.value)
                    setCustomStart(true)
                  }
                }}
              />
            </label>
          </div>
        </div>
        )}

        {/* Duration quick-pick (shown after start time selected) */}
        {!allDay && startTime && (
          <div>
            <label className="text-sm font-bold text-text mb-2 block">
              Duration
            </label>
            <div className="flex gap-2 flex-wrap relative">
              {DURATION_PRESETS.map((preset) => (
                <button
                  key={preset.minutes}
                  type="button"
                  onClick={() => {
                    setDurationMinutes(preset.minutes)
                    setCustomDuration(false)
                    setCustomEndTime('')
                  }}
                  className={`
                    px-3 py-1.5 rounded-md text-sm font-medium transition-colors
                    ${durationMinutes === preset.minutes && !customDuration
                      ? 'bg-primary text-on-primary'
                      : 'bg-surface text-text outline outline-1 -outline-offset-1 outline-edge'
                    }
                  `}
                >
                  {preset.label}
                </button>
              ))}
              <label
                className={`
                  relative px-3 py-1.5 rounded-md text-sm font-medium transition-colors cursor-pointer
                  ${customDuration
                    ? 'bg-primary text-on-primary'
                    : 'bg-surface text-text outline outline-1 -outline-offset-1 outline-edge'
                  }
                `}
              >
                {customDuration && customEndTime
                  ? `Until ${customEndTime}`
                  : 'Custom'}
                <input
                  ref={endTimeInputRef}
                  type="time"
                  value={customEndTime}
                  className="absolute inset-0 opacity-0 w-full h-full cursor-pointer text-base"
                  onChange={(e) => {
                    if (e.target.value) {
                      setCustomEndTime(e.target.value)
                      setCustomDuration(true)
                      setDurationMinutes(null)
                    }
                  }}
                />
              </label>
            </div>
          </div>
        )}

        <RepeatField
          rule={recurrence}
          interval={recurrenceInterval}
          onChange={(rule, interval) => {
            setRecurrence(rule)
            setRecurrenceInterval(interval)
          }}
        />

        <MemberPicker label="Assign to" members={members} value={assignedTo} onChange={setAssignedTo} />

        <Button type="submit" disabled={!canSubmit}>
          {isPending ? 'Creating...' : 'Create event'}
        </Button>
      </form>
    </BottomSheet>
  )
}
