import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'
import { useToastStore } from '@/stores/toast-store'

export interface Task {
  id: string
  household_id: string
  title: string
  description: string | null
  status: string
  priority: number
  assigned_to: string | null
  created_by: string
  due_date: string | null
  completed_at: string | null
  category: string | null
  recurrence_rule: string | null
  recurrence_interval: number
  recurrence_end: string | null
  last_completed_at: string | null
  /** Set while the last tick of a recurring reminder can still be undone. */
  previous_due_date?: string | null
  created_at: string
  updated_at: string
  comment_count?: number
}

export interface TaskCreate {
  title: string
  description?: string
  priority?: number
  assigned_to?: string
  due_date?: string
  category?: string
  recurrence_rule?: string
  recurrence_interval?: number
  recurrence_end?: string
}

/** `null` clears a field; leaving it out keeps the stored value. */
export interface TaskUpdate {
  title?: string
  description?: string | null
  status?: string
  priority?: number
  assigned_to?: string | null
  due_date?: string | null
  category?: string | null
  recurrence_rule?: string | null
  recurrence_interval?: number
  recurrence_end?: string | null
}

export function useTasks(householdId: string, filters?: { status?: string; priority?: number; assigned_to?: string }) {
  const params = new URLSearchParams()
  if (filters?.status) params.set('status', filters.status)
  if (filters?.priority) params.set('priority', String(filters.priority))
  if (filters?.assigned_to) params.set('assigned_to', filters.assigned_to)
  const qs = params.toString()

  return useQuery({
    queryKey: ['tasks', householdId, filters],
    queryFn: () => apiFetch<Task[]>(`/households/${householdId}/tasks${qs ? `?${qs}` : ''}`),
    enabled: !!householdId && hasToken(),
  })
}

export function useCreateTask(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (task: TaskCreate) =>
      apiFetch<Task>(`/households/${householdId}/tasks`, {
        method: 'POST',
        body: JSON.stringify(task),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tasks', householdId] }),
  })
}

export function useUpdateTask(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ taskId, ...update }: TaskUpdate & { taskId: string }) =>
      apiFetch<Task>(`/households/${householdId}/tasks/${taskId}`, {
        method: 'PATCH',
        body: JSON.stringify(update),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tasks', householdId] }),
  })
}

export function useReopenTask(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (taskId: string) =>
      apiFetch<Task>(`/households/${householdId}/tasks/${taskId}/reopen`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tasks', householdId] }),
  })
}

/**
 * Tick a reminder off, with an Undo in the toast. Used wherever a reminder can
 * be completed so the behaviour is the same on Home and on the Reminders page.
 */
export function useCompleteTask(householdId: string) {
  const update = useUpdateTask(householdId)
  const reopen = useReopenTask(householdId)
  const showToast = useToastStore((s) => s.show)

  const complete = (task: Task) => {
    if (update.isPending) return // a second tap must not tick the next occurrence too
    update.mutate(
      { taskId: task.id, status: 'done' },
      {
        onSuccess: (saved) => {
          const again = saved.status !== 'done' && saved.due_date
            ? `, next ${new Date(saved.due_date + 'T00:00:00').toLocaleDateString('en', { month: 'short', day: 'numeric' })}`
            : ''
          showToast(`Done: ${task.title}${again}`, 'info', {
            label: 'Undo',
            run: () => reopen.mutate(task.id),
          })
        },
      },
    )
  }

  return { complete, reopen: (taskId: string) => reopen.mutate(taskId), isPending: update.isPending || reopen.isPending }
}

export function useDeleteTask(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (taskId: string) =>
      apiFetch<void>(`/households/${householdId}/tasks/${taskId}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tasks', householdId] }),
  })
}
