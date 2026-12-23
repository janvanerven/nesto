import { createFileRoute, Navigate, Link } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { useMemo } from 'react'
import { motion } from 'framer-motion'
import { useHouseholds } from '@/api/households'
import { useCurrentUser } from '@/api/user'
import { useTasks } from '@/api/tasks'
import { useEvents } from '@/api/events'
import { useShoppingLists } from '@/api/lists'
import { useBirthdays } from '@/api/birthdays'
import { useAiSettings } from '@/api/assistant'
import { AssistantBox } from '@/components/assistant/assistant-box'
import { Avatar, Card, PriorityDot } from '@/components/ui'
import { birthdayInYear, expandRecurrences } from '@/utils/recurrence'
import { formatDateISO } from '@/utils/dates'

export const Route = createFileRoute('/')({
  component: DashboardPage,
})

function getGreeting(): string {
  const h = new Date().getHours()
  if (h < 12) return 'Good morning'
  if (h < 18) return 'Good afternoon'
  return 'Good evening'
}

function DashboardPage() {
  const auth = useAuth()
  const { data: user } = useCurrentUser()
  const { data: households, isLoading: loadingHouseholds } = useHouseholds()

  if (!auth.isAuthenticated) return <Navigate to="/login" />
  if (loadingHouseholds) {
    return (
      <div className="flex items-center justify-center min-h-[50dvh]">
        <div className="text-primary text-xl font-bold animate-pulse">Loading...</div>
      </div>
    )
  }
  if (!households || households.length === 0) return <Navigate to="/onboarding" />

  const household = households[0]

  return (
    <div className="pb-4">
      {/* Header */}
      <div className="flex items-center justify-between mt-2 mb-6">
        <div>
          <h1 className="text-2xl font-extrabold text-text">
            {getGreeting()}, {user?.first_name || user?.display_name?.split(' ')[0] || 'there'}
          </h1>
          <p className="text-xl font-semibold text-text mt-1">{household.name}</p>
        </div>
        <Avatar name={user?.display_name || '?'} src={user?.avatar_url} />
      </div>

      <DashboardAssistant householdId={household.id} />

      <div className="space-y-6">
        <RemindersSummary householdId={household.id} />
        <UpcomingSummary householdId={household.id} />
        <ListsSummary householdId={household.id} />
      </div>
    </div>
  )
}

function DashboardAssistant({ householdId }: { householdId: string }) {
  const { data: aiSettings } = useAiSettings(householdId)
  if (!aiSettings?.has_key) return null
  return <AssistantBox householdId={householdId} />
}

function RemindersSummary({ householdId }: { householdId: string }) {
  const { data: tasks, isLoading } = useTasks(householdId)

  const pending = (tasks?.filter((t) => t.status !== 'done') || []).sort((a, b) => {
    if (!a.due_date && !b.due_date) return 0
    if (!a.due_date) return 1
    if (!b.due_date) return -1
    return a.due_date.localeCompare(b.due_date)
  })
  const todayStr = formatDateISO(new Date())
  const overdue = pending.filter((t) => t.due_date && t.due_date < todayStr)

  return (
    <section>
      <div className="flex items-center justify-between mb-2">
        <h2 className="text-lg font-bold text-text">Reminders</h2>
        <Link to="/tasks" className="text-sm font-medium text-primary">View all</Link>
      </div>

      {isLoading ? (
        <Skeleton count={2} />
      ) : pending.length === 0 ? (
        <Card>
          <p className="text-sm text-text-muted">All caught up!</p>
        </Card>
      ) : (
        <Card>
          <p className="text-sm text-text-muted mb-3">
            <span className="font-semibold text-text">{pending.length}</span> open
            {overdue.length > 0 && (
              <span className="text-accent"> · {overdue.length} overdue</span>
            )}
          </p>
          <div className="space-y-2.5">
            {pending.slice(0, 3).map((task) => (
              <div key={task.id} className="flex items-center gap-2.5">
                <PriorityDot priority={task.priority} />
                <p className="flex-1 text-sm font-medium text-text truncate">{task.title}</p>
                {task.due_date && (
                  <p className="text-xs text-text-muted shrink-0">{formatDueShort(task.due_date)}</p>
                )}
              </div>
            ))}
          </div>
        </Card>
      )}
    </section>
  )
}

function UpcomingSummary({ householdId }: { householdId: string }) {
  const today = useMemo(() => {
    const t = new Date()
    t.setHours(0, 0, 0, 0)
    return t
  }, [])
  const todayStr = formatDateISO(today)
  const end = useMemo(() => {
    const e = new Date(today)
    e.setDate(e.getDate() + 7)
    return e
  }, [today])
  const endStr = formatDateISO(end)

  const { data: events, isLoading: loadingEvents } = useEvents(householdId, todayStr, endStr)
  const { data: birthdays, isLoading: loadingBirthdays } = useBirthdays(householdId)
  const isLoading = loadingEvents || loadingBirthdays

  const items = useMemo(() => {
    type Item = { date: Date; label: string; allDay: boolean; key: string }
    const result: Item[] = []

    if (events) {
      for (const occ of expandRecurrences(events, today, end)) {
        result.push({
          date: occ.occurrenceStart,
          label: occ.event.title,
          allDay: occ.event.all_day,
          key: `event-${occ.event.id}-${occ.occurrenceStart.getTime()}`,
        })
      }
    }

    if (birthdays) {
      for (const b of birthdays) {
        for (const year of [today.getFullYear(), today.getFullYear() + 1]) {
          const date = birthdayInYear(b.birth_month, b.birth_day, year)
          if (date >= today && date < end) {
            result.push({
              date,
              label: `🎂 ${b.person_name}'s Birthday`,
              allDay: true,
              key: `birthday-${b.id}`,
            })
            break
          }
        }
      }
    }

    return result.sort((a, b) => a.date.getTime() - b.date.getTime()).slice(0, 5)
  }, [events, birthdays, today, end])

  return (
    <section>
      <div className="flex items-center justify-between mb-2">
        <h2 className="text-lg font-bold text-text">Upcoming</h2>
        <Link to="/calendar" className="text-sm font-medium text-primary">View all</Link>
      </div>

      {isLoading ? (
        <Skeleton count={2} />
      ) : items.length === 0 ? (
        <Card>
          <p className="text-sm text-text-muted">Nothing scheduled this week</p>
        </Card>
      ) : (
        <Card>
          <div className="space-y-2.5">
            {items.map((item) => (
              <div key={item.key} className="flex items-center gap-2.5">
                <span className="text-xs font-medium text-primary shrink-0 w-20">
                  {item.allDay
                    ? formatOccurrenceDateOnly(item.date)
                    : formatOccurrenceDate(item.date)}
                </span>
                <p className="flex-1 text-sm font-medium text-text truncate">{item.label}</p>
              </div>
            ))}
          </div>
        </Card>
      )}
    </section>
  )
}

function formatOccurrenceDate(d: Date): string {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const dateOnly = new Date(d)
  dateOnly.setHours(0, 0, 0, 0)
  const diff = Math.round((dateOnly.getTime() - today.getTime()) / (1000 * 60 * 60 * 24))
  const time = d.toLocaleTimeString('en', { hour: 'numeric', minute: '2-digit', hour12: false })
  if (diff === 0) return `Today ${time}`
  if (diff === 1) return `Tmrw ${time}`
  return `${d.toLocaleDateString('en', { weekday: 'short' })} ${time}`
}

function formatOccurrenceDateOnly(d: Date): string {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const dateOnly = new Date(d)
  dateOnly.setHours(0, 0, 0, 0)
  const diff = Math.round((dateOnly.getTime() - today.getTime()) / (1000 * 60 * 60 * 24))
  if (diff === 0) return 'Today'
  if (diff === 1) return 'Tomorrow'
  return d.toLocaleDateString('en', { weekday: 'short' })
}

function ListsSummary({ householdId }: { householdId: string }) {
  const { data: lists, isLoading } = useShoppingLists(householdId, 'active')

  return (
    <section>
      <div className="flex items-center justify-between mb-2">
        <h2 className="text-lg font-bold text-text">Lists</h2>
        <Link to="/lists" className="text-sm font-medium text-primary">View all</Link>
      </div>

      {isLoading ? (
        <Skeleton count={2} />
      ) : !lists?.length ? (
        <Card>
          <p className="text-sm text-text-muted">No active lists</p>
        </Card>
      ) : (
        <Card>
          <p className="text-sm text-text-muted mb-3">
            <span className="font-semibold text-text">{lists.length}</span> active list{lists.length !== 1 ? 's' : ''}
          </p>
          <div className="space-y-2.5">
            {lists.slice(0, 3).map((list) => (
              <div key={list.id} className="flex items-center gap-2.5">
                <PriorityDot priority={list.priority} />
                <p className="flex-1 text-sm font-medium text-text truncate">
                  {list.name || 'Untitled list'}
                </p>
                <p className="text-xs text-text-muted shrink-0">
                  {list.item_count > 0 ? `${list.checked_count}/${list.item_count}` : 'Empty'}
                </p>
              </div>
            ))}
          </div>
        </Card>
      )}
    </section>
  )
}

function Skeleton({ count }: { count: number }) {
  return (
    <div className="space-y-2">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="h-10 bg-surface rounded-[var(--radius-card)] animate-pulse" />
      ))}
    </div>
  )
}

function formatDueShort(dateStr: string): string {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const date = new Date(dateStr + 'T00:00:00')
  const diffDays = Math.round((date.getTime() - today.getTime()) / (1000 * 60 * 60 * 24))

  if (diffDays === 0) return 'Today'
  if (diffDays === 1) return 'Tomorrow'
  if (diffDays === -1) return 'Yesterday'
  if (diffDays < -1) return `${Math.abs(diffDays)}d ago`
  if (diffDays <= 7) return date.toLocaleDateString('en', { weekday: 'short' })
  return date.toLocaleDateString('en', { month: 'short', day: 'numeric' })
}
