import { useRef } from 'react'
import { useQuery, type QueryClient, type QueryKey } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'
import { useToastStore } from '@/stores/toast-store'
import { currentUserId, defineOffline, newId, patchCached, useOfflineMutation } from '@/offline/define'
import { firstIndexOnOrAfter, occurrenceDate, parseISODate, ymdOf, ymdToISO } from '@/utils/recurrence'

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
  /** First date of the recurring series. */
  recurrence_anchor?: string | null
  /** People who take turns on a repeating reminder. Empty when nobody does. */
  rotation?: string[]
  created_at: string
  updated_at: string
  comment_count?: number
}

export interface TaskCreate {
  /** Chosen by the app so a create that is sent twice stays one reminder. */
  id?: string
  title: string
  description?: string
  priority?: number
  assigned_to?: string
  due_date?: string
  category?: string
  recurrence_rule?: string
  recurrence_interval?: number
  recurrence_end?: string
  rotation?: string[]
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
  rotation?: string[] | null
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

// --- What a change looks like before the server has confirmed it ---

type TaskFilters = { status?: string; priority?: number; assigned_to?: string } | undefined

function matches(task: Task, key: QueryKey): boolean {
  const filters = key[2] as TaskFilters
  if (filters?.status && task.status !== filters.status) return false
  if (filters?.priority && task.priority !== filters.priority) return false
  if (filters?.assigned_to && task.assigned_to !== filters.assigned_to) return false
  return true
}

function findTask(qc: QueryClient, householdId: string, taskId: string): Task | undefined {
  for (const [, rows] of qc.getQueriesData<Task[]>({ queryKey: ['tasks', householdId] })) {
    const found = Array.isArray(rows) ? rows.find((t) => t.id === taskId) : undefined
    if (found) return found
  }
  return undefined
}

/** Put a task into every cached list it belongs in, and take it out of the others. */
function placeTask(qc: QueryClient, householdId: string, task: Task) {
  patchCached<Task>(qc, ['tasks', householdId], (rows, key) => {
    const at = rows.findIndex((t) => t.id === task.id)
    if (!matches(task, key)) return at === -1 ? rows : rows.filter((t) => t.id !== task.id)
    if (at === -1) return [task, ...rows]
    const next = rows.slice()
    next[at] = task
    return next
  })
}

/** Mirrors task_service.update_task for status "done"; the server has the last word. */
export function predictCompletion(task: Task, today: Date = new Date()): Task {
  const now = new Date().toISOString()
  const finished = { ...task, status: 'done', completed_at: task.completed_at ?? now }
  if (!task.recurrence_rule || !task.due_date) return finished
  const anchor = parseISODate(task.recurrence_anchor ?? task.due_date)
  const todayISO = ymdToISO(ymdOf(today))
  const after = parseISODate(task.due_date > todayISO ? task.due_date : todayISO)
  const dayAfter = ymdOf(new Date(after.y, after.m - 1, after.d + 1))
  const interval = task.recurrence_interval || 1
  const next = ymdToISO(
    occurrenceDate(anchor, task.recurrence_rule, interval,
      firstIndexOnOrAfter(anchor, task.recurrence_rule, interval, dayAfter)),
  )
  if (task.recurrence_end && next > task.recurrence_end) return finished
  // A chore passes to the next person in the rotation
  const rotation = task.rotation ?? []
  const assigned_to = rotation.length > 1
    ? rotation[(rotation.indexOf(task.assigned_to ?? '') + 1) % rotation.length]
    : task.assigned_to
  return { ...task, assigned_to, previous_due_date: task.due_date, due_date: next, last_completed_at: now, completed_at: null }
}

function predictReopen(task: Task): Task {
  if (task.status === 'done') return { ...task, status: 'pending', completed_at: null }
  if (task.previous_due_date) {
    return { ...task, due_date: task.previous_due_date, previous_due_date: null, last_completed_at: null }
  }
  return task
}

const createTask = defineOffline<{ householdId: string; task: TaskCreate & { id: string } }, Task>({
  name: 'task.create',
  request: ({ householdId, task }) => ({ method: 'POST', path: `/households/${householdId}/tasks`, body: task }),
  provisional: (qc, { householdId, task }) => {
    const now = new Date().toISOString()
    return {
      household_id: householdId,
      description: null,
      status: 'pending',
      priority: 3,
      created_by: currentUserId(qc),
      due_date: null,
      completed_at: null,
      category: null,
      recurrence_rule: null,
      recurrence_interval: 1,
      recurrence_end: null,
      last_completed_at: null,
      previous_due_date: null,
      created_at: now,
      updated_at: now,
      comment_count: 0,
      ...task,
      rotation: task.recurrence_rule && (task.rotation?.length ?? 0) > 1 ? task.rotation : [],
      assigned_to: task.assigned_to ?? (task.recurrence_rule && (task.rotation?.length ?? 0) > 1 ? task.rotation![0] : null),
      recurrence_anchor: task.recurrence_rule ? (task.due_date ?? null) : null,
    }
  },
  apply: (qc, v) => placeTask(qc, v.householdId, createTask.provisional!(qc, v)),
  touches: ({ householdId }) => [['tasks', householdId]],
})

const updateTask = defineOffline<{ householdId: string; taskId: string; update: TaskUpdate }, Task>({
  name: 'task.update',
  request: ({ householdId, taskId, update }) => ({
    method: 'PATCH', path: `/households/${householdId}/tasks/${taskId}`, body: update,
  }),
  provisional: (qc, { householdId, taskId, update }) => {
    const task = findTask(qc, householdId, taskId)
    if (!task) return undefined as unknown as Task
    const { status, ...fields } = update
    let next = { ...task, ...fields, rotation: fields.rotation ?? task.rotation, updated_at: new Date().toISOString() } as Task
    if (!next.recurrence_rule || (next.rotation?.length ?? 0) < 2) next.rotation = []
    if ('due_date' in fields || 'recurrence_rule' in fields) {
      next.recurrence_anchor = next.recurrence_rule ? next.due_date : null
      next.previous_due_date = null
    }
    if (status === 'done') next = predictCompletion(next)
    else if (status) next = { ...next, status, completed_at: null }
    return next
  },
  apply: (qc, v) => {
    // Computed from what is on screen now, so do it before anything is replaced
    const next = updateTask.provisional!(qc, v)
    if (next) placeTask(qc, v.householdId, next)
  },
  touches: ({ householdId }) => [['tasks', householdId]],
})

const reopenTask = defineOffline<{ householdId: string; taskId: string }, Task>({
  name: 'task.reopen',
  request: ({ householdId, taskId }) => ({ method: 'POST', path: `/households/${householdId}/tasks/${taskId}/reopen` }),
  apply: (qc, { householdId, taskId }) => {
    const task = findTask(qc, householdId, taskId)
    if (task) placeTask(qc, householdId, predictReopen(task))
  },
  touches: ({ householdId }) => [['tasks', householdId]],
})

const deleteTask = defineOffline<{ householdId: string; taskId: string }, void>({
  name: 'task.delete',
  request: ({ householdId, taskId }) => ({ method: 'DELETE', path: `/households/${householdId}/tasks/${taskId}` }),
  apply: (qc, { householdId, taskId }) =>
    patchCached<Task>(qc, ['tasks', householdId], (rows) => rows.filter((t) => t.id !== taskId)),
  touches: ({ householdId }) => [['tasks', householdId]],
})

export function useCreateTask(householdId: string) {
  return useOfflineMutation(createTask, (task: TaskCreate) => ({
    householdId,
    task: { ...task, id: task.id ?? newId() },
  }))
}

export function useUpdateTask(householdId: string) {
  return useOfflineMutation(updateTask, ({ taskId, ...update }: TaskUpdate & { taskId: string }) => ({
    householdId, taskId, update,
  }))
}

export function useReopenTask(householdId: string) {
  return useOfflineMutation(reopenTask, (taskId: string) => ({ householdId, taskId }))
}

export function useDeleteTask(householdId: string) {
  return useOfflineMutation(deleteTask, (taskId: string) => ({ householdId, taskId }))
}

/**
 * Tick a reminder off, with an Undo in the toast. Used wherever a reminder can
 * be completed so the behaviour is the same on Home and on the Reminders page.
 * Works offline: the tick shows at once and is sent when there is a connection.
 */
export function useCompleteTask(householdId: string) {
  const update = useUpdateTask(householdId)
  const reopen = useReopenTask(householdId)
  const showToast = useToastStore((s) => s.show)
  const lastTick = useRef(new Map<string, number>())

  const complete = (task: Task) => {
    // A second tap must not tick the next occurrence too
    const now = Date.now()
    if (now - (lastTick.current.get(task.id) ?? 0) < 1500) return
    lastTick.current.set(task.id, now)

    const predicted = predictCompletion(task)
    update.mutate({ taskId: task.id, status: 'done' })
    const again = predicted.status !== 'done' && predicted.due_date
      ? `, next ${new Date(predicted.due_date + 'T00:00:00').toLocaleDateString('en', { month: 'short', day: 'numeric' })}`
      : ''
    showToast(`Done: ${task.title}${again}`, 'info', {
      label: 'Undo',
      run: () => reopen.mutate(task.id),
    })
  }

  return { complete, reopen: (taskId: string) => reopen.mutate(taskId), isPending: update.isPending || reopen.isPending }
}

export interface TaskStats {
  days: number
  members: { user_id: string; completed: number }[]
  recent: { task_id: string; title: string; user_id: string | null; due_date: string | null; completed_at: string }[]
}

/** Who ticked off how much lately: the fairness view for shared chores. */
export function useTaskStats(householdId: string, enabled = true) {
  return useQuery({
    queryKey: ['task-stats', householdId],
    queryFn: () => apiFetch<TaskStats>(`/households/${householdId}/tasks/stats`),
    enabled: enabled && !!householdId && hasToken(),
  })
}
