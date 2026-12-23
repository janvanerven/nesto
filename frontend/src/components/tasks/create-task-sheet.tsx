import { RotationPicker } from './rotation-picker'
import { afterSubmit } from '@/utils/submit'
import { useEffect, useRef, useState } from 'react'
import { Button, Input, BottomSheet, ChoiceChips, DateField, MemberPicker, RepeatField, PRIORITY_OPTIONS, RECURRENCE_OPTIONS, SheetTitle } from '@/components/ui'
import type { TaskCreate } from '@/api/tasks'
import type { HouseholdMember } from '@/api/households'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface CreateReminderSheetProps {
  open: boolean
  onClose: () => void
  onSubmit: (task: TaskCreate) => void | Promise<unknown>
  isPending: boolean
  members: HouseholdMember[]
  /** Prefill applied when the sheet opens; changes while open are ignored. */
  initialValues?: Partial<TaskCreate>
}

/** TaskCreate fields this sheet doesn't render; carried through to onSubmit. */
type HiddenTaskFields = Pick<TaskCreate, 'description' | 'category' | 'recurrence_end'>
const NO_HIDDEN_FIELDS: HiddenTaskFields = {}

export function CreateReminderSheet({ open, onClose, onSubmit, isPending, members, initialValues }: CreateReminderSheetProps) {
  const [title, setTitle] = useState('')
  const [priority, setPriority] = useState(3)
  const [assignedTo, setAssignedTo] = useState<string | null>(null)
  const [dueDate, setDueDate] = useState<string | null>(null)
  const [recurrence, setRecurrence] = useState<string | null>(null)
  const [rotation, setRotation] = useState<string[]>([])
  const [recurrenceInterval, setRecurrenceInterval] = useState(1)
  const [hidden, setHidden] = useState<HiddenTaskFields>(NO_HIDDEN_FIELDS)
  const titleRef = useRef<HTMLInputElement>(null)

  useScrollLock(open)

  // Prefill when the sheet opens with initialValues. A plain open only drops
  // hidden fields left by an earlier prefilled open; visible state is untouched.
  useEffect(() => {
    if (!open) return
    if (!initialValues) {
      setHidden(NO_HIDDEN_FIELDS)
      return
    }
    const p = initialValues.priority
    const rule = initialValues.recurrence_rule
    const interval = initialValues.recurrence_interval
    setTitle(initialValues.title ?? '')
    setPriority(p !== undefined && Number.isInteger(p) && p >= 1 && p <= 4 ? p : 3)
    setAssignedTo(initialValues.assigned_to || null)
    setDueDate(initialValues.due_date || null)
    setRecurrence(RECURRENCE_OPTIONS.some((o) => o.value === rule) ? rule ?? null : null)
    setRecurrenceInterval(interval !== undefined && Number.isInteger(interval) && interval >= 1 ? interval : 1)
    const next: HiddenTaskFields = {}
    if (initialValues.description != null) next.description = initialValues.description
    if (initialValues.category != null) next.category = initialValues.category
    if (initialValues.recurrence_end != null) next.recurrence_end = initialValues.recurrence_end
    setHidden(next)
  }, [open])

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim()) return
    const task: TaskCreate = {
      title: title.trim(),
      priority,
      assigned_to: assignedTo || undefined,
      due_date: dueDate || undefined,
    }
    if (dueDate && recurrence) {
      task.recurrence_rule = recurrence
      task.recurrence_interval = recurrenceInterval
      if (hidden.recurrence_end !== undefined) task.recurrence_end = hidden.recurrence_end
      if (rotation.length > 1) task.rotation = rotation
    }
    if (hidden.description !== undefined) task.description = hidden.description
    if (hidden.category !== undefined) task.category = hidden.category
    afterSubmit(onSubmit(task), () => {
      setTitle('')
      setPriority(3)
      setAssignedTo(null)
      setDueDate(null)
      setRecurrence(null)
      setRotation([])
      setRecurrenceInterval(1)
      setHidden(NO_HIDDEN_FIELDS)
    })
  }

  return (
    <BottomSheet open={open} onClose={onClose} onOpened={() => titleRef.current?.focus()}>
      <SheetTitle>New reminder</SheetTitle>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Input
          ref={titleRef}
          label="What do you want to be reminded of?"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />

        <MemberPicker label="Assign to" members={members} value={assignedTo} onChange={setAssignedTo} />

      <DateField label="Due date" value={dueDate ?? ''} onChange={(v) => setDueDate(v || null)} />

      {dueDate && (
        <RepeatField
          rule={recurrence}
          interval={recurrenceInterval}
          onChange={(rule, interval) => {
            setRecurrence(rule)
            setRecurrenceInterval(interval)
          }}
        />
      )}

      {dueDate && recurrence && (
        <RotationPicker members={members} value={rotation} onChange={setRotation} />
      )}

      <ChoiceChips label="Priority" options={PRIORITY_OPTIONS} value={priority} onChange={setPriority} fill />

      <Button type="submit" disabled={!title.trim() || isPending}>
          {isPending ? 'Adding...' : 'Add reminder'}
        </Button>
      </form>
    </BottomSheet>
  )
}
