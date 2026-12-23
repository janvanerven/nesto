import { RotationPicker } from './rotation-picker'
import { useState, useEffect } from 'react'
import { Button, Input, BottomSheet, ChoiceChips, DateField, MemberPicker, RepeatField, PRIORITY_OPTIONS, SheetTitle } from '@/components/ui'
import type { Task, TaskUpdate } from '@/api/tasks'
import type { HouseholdMember } from '@/api/households'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface EditReminderSheetProps {
  task: Task | null
  open: boolean
  onClose: () => void
  onSubmit: (update: TaskUpdate & { taskId: string }) => void
  onDelete: (taskId: string) => void
  isPending: boolean
  members: HouseholdMember[]
}

export function EditReminderSheet({
  task,
  open,
  onClose,
  onSubmit,
  onDelete,
  isPending,
  members,
}: EditReminderSheetProps) {
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [priority, setPriority] = useState(3)
  const [assignedTo, setAssignedTo] = useState<string | null>(null)
  const [rotation, setRotation] = useState<string[]>([])
  const [dueDate, setDueDate] = useState<string | null>(null)
  const [recurrence, setRecurrence] = useState<string | null>(null)
  const [recurrenceInterval, setRecurrenceInterval] = useState(1)
  const [confirmDelete, setConfirmDelete] = useState(false)

  useScrollLock(open)

  useEffect(() => {
    if (!task) return
    setTitle(task.title)
    setDescription(task.description ?? '')
    setPriority(task.priority)
    setAssignedTo(task.assigned_to)
    setDueDate(task.due_date)
    setRecurrence(task.recurrence_rule)
    setRecurrenceInterval(task.recurrence_interval ?? 1)
    setRotation(task.rotation ?? [])
    setConfirmDelete(false)
  }, [task])

  if (!task) return null

  function handleSubmit(e: React.FormEvent): void {
    e.preventDefault()
    if (!task || !title.trim()) return

    const update: TaskUpdate & { taskId: string } = {
      taskId: task.id,
      title: title.trim(),
      description: description.trim() || null,
      priority,
      assigned_to: assignedTo ?? null,
      due_date: dueDate ?? null,
      recurrence_rule: dueDate && recurrence ? recurrence : null,
      recurrence_interval: dueDate && recurrence ? recurrenceInterval : undefined,
      rotation: dueDate && recurrence && rotation.length > 1 ? rotation : [],
    }

    onSubmit(update)
  }

  function handleDeleteClick(): void {
    if (!task) return
    if (confirmDelete) {
      onDelete(task.id)
    } else {
      setConfirmDelete(true)
    }
  }

  const canSubmit = title.trim() && !isPending

  return (
    <BottomSheet open={open} onClose={onClose}>
      <SheetTitle onClose={onClose}>Edit reminder</SheetTitle>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Input
          label="Reminder"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />

        {/* Description */}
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

      {/* Recurring reminder note */}
        {task.recurrence_rule && (
          <p className="text-xs text-text-muted">
            Changes apply to all future occurrences of this recurring reminder.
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
            {confirmDelete ? 'Confirm' : 'Delete'}
          </Button>
        </div>
      </form>
    </BottomSheet>
  )
}
