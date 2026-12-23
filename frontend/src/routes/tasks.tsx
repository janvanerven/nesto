import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useHouseholds, useHouseholdMembers } from '@/api/households'
import { useTasks, useCreateTask, useUpdateTask, useDeleteTask, useCompleteTask, useTaskStats } from '@/api/tasks'
import { useCurrentUser } from '@/api/user'
import { TaskCard } from '@/components/tasks/task-card'
import { CreateReminderSheet } from '@/components/tasks/create-task-sheet'
import { EditReminderSheet } from '@/components/tasks/edit-task-sheet'
import { CommentsSheet } from '@/components/comments/comments-sheet'
import { Avatar, Fab, Card } from '@/components/ui'
import type { Task } from '@/api/tasks'

export const Route = createFileRoute('/tasks')({
  component: TasksPage,
})

function TasksPage() {
  const auth = useAuth()
  const { data: households } = useHouseholds()
  const [showCreate, setShowCreate] = useState(false)
  const [editingTask, setEditingTask] = useState<Task | null>(null)
  const [filter, setFilter] = useState<'pending' | 'done'>('pending')

  if (!auth.user) return <Navigate to="/login" />
  if (!households?.length) return <Navigate to="/onboarding" />

  const householdId = households[0].id

  return (
    <TasksContent
      householdId={householdId}
      filter={filter}
      setFilter={setFilter}
      showCreate={showCreate}
      setShowCreate={setShowCreate}
      editingTask={editingTask}
      setEditingTask={setEditingTask}
    />
  )
}

function TasksContent({
  householdId,
  filter,
  setFilter,
  showCreate,
  setShowCreate,
  editingTask,
  setEditingTask,
}: {
  householdId: string
  filter: 'pending' | 'done'
  setFilter: (f: 'pending' | 'done') => void
  showCreate: boolean
  setShowCreate: (v: boolean) => void
  editingTask: Task | null
  setEditingTask: (t: Task | null) => void
}) {
  const [commentingTask, setCommentingTask] = useState<Task | null>(null)
  const { data: tasks, isLoading } = useTasks(householdId, { status: filter })
  const { data: members = [] } = useHouseholdMembers(householdId)
  const createMutation = useCreateTask(householdId)
  const updateMutation = useUpdateTask(householdId)
  const deleteMutation = useDeleteTask(householdId)

  const { data: user } = useCurrentUser()
  const { complete, reopen } = useCompleteTask(householdId)
  const { data: stats } = useTaskStats(householdId, filter === 'done')
  const [mineOnly, setMineOnly] = useState(false)
  const mineCount = tasks?.filter((t) => t.assigned_to === user?.id).length ?? 0

  const sortedTasks = tasks?.filter((t) => !mineOnly || t.assigned_to === user?.id).sort((a, b) => {
    // Completed: most recently finished first
    if (filter === 'done') return (b.completed_at ?? '').localeCompare(a.completed_at ?? '')
    if (!a.due_date && !b.due_date) return 0
    if (!a.due_date) return 1
    if (!b.due_date) return -1
    return a.due_date.localeCompare(b.due_date)
  })

  const filters = [
    { key: 'pending' as const, label: 'Active' },
    { key: 'done' as const, label: 'Completed' },
  ]

  return (
    <div className="pb-4">
      <h1 className="text-2xl font-extrabold text-text mt-2 mb-4">Reminders</h1>

      {/* Filter tabs */}
      <div className="flex gap-2 mb-4">
        {filters.map((f) => (
          <button
            key={f.key}
            onClick={() => setFilter(f.key)}
            className={`
              px-4 py-2 rounded-full text-sm font-medium transition-all
              ${filter === f.key
                ? 'bg-primary text-white'
                : 'bg-text/5 text-text-muted hover:bg-text/10'
              }
            `}
          >
            {f.label}
          </button>
        ))}
        {members.length > 1 && (
          <button
            onClick={() => setMineOnly(!mineOnly)}
            aria-pressed={mineOnly}
            className={`
              ml-auto px-4 py-2 rounded-full text-sm font-medium transition-all
              ${mineOnly ? 'bg-secondary text-white' : 'bg-text/5 text-text-muted hover:bg-text/10'}
            `}
          >
            Mine{mineCount > 0 ? ` (${mineCount})` : ''}
          </button>
        )}
      </div>

      {filter === 'done' && members.length > 1 && !!stats?.members.length && (
        <Card className="mb-4">
          <p className="text-sm font-bold text-text mb-2">Ticked off in the last {stats.days} days</p>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {stats.members.map((row) => {
              const member = members.find((m) => m.id === row.user_id)
              return (
                <div key={row.user_id} className="flex items-center gap-2">
                  <Avatar name={member?.display_name ?? '?'} src={member?.avatar_url} size="sm" />
                  <span className="text-sm text-text">
                    {member ? member.first_name || member.display_name.split(' ')[0] : 'Former member'}
                    <span className="font-bold"> {row.completed}</span>
                  </span>
                </div>
              )
            })}
          </div>
        </Card>
      )}

      {/* Task list */}
      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-20 bg-surface rounded-[var(--radius-card)] animate-pulse" />
          ))}
        </div>
      ) : !sortedTasks?.length ? (
        <Card className="text-center py-8">
          <p className="text-4xl mb-3">&#10024;</p>
          <p className="font-semibold text-text">
            {mineOnly ? 'Nothing assigned to you' : filter === 'done' ? 'No completed reminders' : 'No reminders yet'}
          </p>
          <p className="text-sm text-text-muted mt-1">
            {mineOnly
              ? 'Reminders assigned to you show up here.'
              : filter === 'done' ? 'Complete some reminders to see them here.' : 'Tap + to add your first reminder.'}
          </p>
        </Card>
      ) : (
        <motion.div className="space-y-3">
          <AnimatePresence>
            {sortedTasks.map((task, i) => (
              <motion.div
                key={task.id}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, x: -200 }}
                transition={{ delay: i * 0.05 }}
              >
                <TaskCard
                  task={task}
                  members={members}
                  commentCount={task.comment_count ?? 0}
                  onComplete={() => (task.status === 'done' ? reopen(task.id) : complete(task))}
                  onDelete={(id) => void deleteMutation.undoable(id, `Deleted: ${task.title}`)}
                  onEdit={(t) => setEditingTask(t)}
                  onComments={() => setCommentingTask(task)}
                />
              </motion.div>
            ))}
          </AnimatePresence>
        </motion.div>
      )}

      {/* FAB */}
      <Fab pulse={!sortedTasks?.length} onClick={() => setShowCreate(true)}>
        +
      </Fab>

      {/* Edit sheet */}
      <EditReminderSheet
        task={editingTask}
        open={!!editingTask}
        onClose={() => setEditingTask(null)}
        onSubmit={async (update) => {
          await updateMutation.mutateAsync(update)
          setEditingTask(null)
        }}
        onDelete={async (id) => {
          await deleteMutation.undoable(id, `Deleted: ${editingTask?.title ?? 'reminder'}`)
          setEditingTask(null)
        }}
        isPending={updateMutation.isPending || deleteMutation.isPending}
        members={members}
      />

      {/* Create sheet */}
      <CreateReminderSheet
        open={showCreate}
        onClose={() => setShowCreate(false)}
        onSubmit={async (task) => {
          await createMutation.mutateAsync(task)
          setShowCreate(false)
        }}
        isPending={createMutation.isPending}
        members={members}
      />

      {/* Comments sheet */}
      <CommentsSheet
        isOpen={!!commentingTask}
        onClose={() => setCommentingTask(null)}
        householdId={householdId}
        entityType="task"
        entityId={commentingTask?.id ?? ''}
        entityTitle={commentingTask?.title ?? ''}
      />
    </div>
  )
}
