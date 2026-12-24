import { createFileRoute, Navigate, Link } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { useMemo, useState } from 'react'
import { useHouseholds, useHouseholdMembers } from '@/api/households'
import { useCurrentUser } from '@/api/user'
import { useTasks, useCreateTask, useCompleteTask } from '@/api/tasks'
import { useNotices } from '@/api/notices'
import { useInbox } from '@/api/inbox'
import { CreateReminderSheet } from '@/components/tasks/create-task-sheet'
import { useEvents } from '@/api/events'
import { useShoppingLists } from '@/api/lists'
import { useBirthdays, type Birthday } from '@/api/birthdays'
import { useAiSettings } from '@/api/assistant'
import { AssistantBox } from '@/components/assistant/assistant-box'
import { CelesteRow } from '@/components/assistant/celeste-panel'
import { AvizoBell } from '@/components/notifications/avizo-bell'
import { avizoOrigin, celesteOrigin } from '@/auth/config'
import { useOnline } from '@/offline/offline-banner'
import { Bell, Cake, Flame, Search } from 'lucide-react'
import { Avatar, Card, EmptyState, Mascot, PriorityDot } from '@/components/ui'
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
  const { data: inbox } = useInbox()
  const online = useOnline()

  if (!auth.user) return <Navigate to="/login" />
  if (loadingHouseholds) {
    return (
      <div className="flex items-center justify-center min-h-[50dvh]">
        <div className="text-primary text-xl font-bold animate-pulse">Loading...</div>
      </div>
    )
  }
  if (!households || households.length === 0) return <Navigate to="/onboarding" />

  const household = households[0]
  const unread = inbox?.unread ?? 0

  return (
    <div className="pb-4">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 mt-2 mb-6">
        <Mascot who="beatrice" size={48} />
        <div className="flex-1 min-w-0">
          <p className="eyebrow truncate">{household.name}</p>
          <h1 className="text-xl font-bold text-text mt-0.5 leading-tight">
            {getGreeting()}, {user?.first_name || user?.display_name?.split(' ')[0] || 'there'}
          </h1>
        </div>
        <div className="flex items-center gap-1">
          <Link
            to="/search"
            aria-label="Search"
            className="w-10 h-10 rounded-lg flex items-center justify-center text-text-muted hover:bg-tint"
          >
            <Search size={20} strokeWidth={1.75} aria-hidden="true" />
          </Link>
          {/* With Avizo, the bell is the household's shared one. Offline it can't load: then Nesto's own inbox, from this device. */}
          {avizoOrigin && online ? (
            <AvizoBell origin={avizoOrigin} />
          ) : (
            <Link
              to="/inbox"
              aria-label={unread ? `Inbox, ${unread} unread` : 'Inbox'}
              className="relative w-10 h-10 rounded-lg flex items-center justify-center text-text-muted hover:bg-tint"
            >
              <Bell size={20} strokeWidth={1.75} aria-hidden="true" />
              {!!unread && (
                <span className="absolute top-1 right-1 min-w-[1.1rem] h-[1.1rem] px-1 rounded-full bg-primary text-on-primary text-[0.65rem] font-bold flex items-center justify-center">
                  {unread > 9 ? '9+' : unread}
                </span>
              )}
            </Link>
          )}
          <Avatar name={user?.display_name || '?'} src={user?.avatar_url} />
        </div>
      </div>

      {celesteOrigin ? <CelesteRow className="mb-6" /> : <DashboardAssistant householdId={household.id} />}

      <div className="space-y-6">
        <PinnedNotes householdId={household.id} />
        <RemindersSummary householdId={household.id} />
        <UpcomingSummary householdId={household.id} />
        <ListsSummary householdId={household.id} />
        <QuietHouse householdId={household.id} />
      </div>
    </div>
  )
}

/** Nothing to do and nothing to buy: a scene instead of a page of empty boxes. */
function QuietHouse({ householdId }: { householdId: string }) {
  const { data: tasks } = useTasks(householdId)
  const { data: lists } = useShoppingLists(householdId, 'active')
  if (!tasks || !lists) return null
  if (lists.length > 0 || tasks.some((t) => t.status !== 'done')) return null
  return (
    <EmptyState title="All quiet at home" place="terrace" cast="bas">
      Nothing to do and nothing to buy. Add a reminder or a list when something comes up.
    </EmptyState>
  )
}

function DashboardAssistant({ householdId }: { householdId: string }) {
  const { data: aiSettings } = useAiSettings(householdId)
  if (!aiSettings?.has_key) return null
  return <AssistantBox householdId={householdId} />
}

function PinnedNotes({ householdId }: { householdId: string }) {
  const { data: notices = [] } = useNotices(householdId, { limit: 20, offset: 0 })
  const { data: members = [] } = useHouseholdMembers(householdId)
  const pinned = notices.filter((n) => n.pinned).slice(0, 2)
  if (pinned.length === 0) return null

  return (
    <section className="space-y-2">
      {pinned.map((notice) => {
        const author = members.find((m) => m.id === notice.author_id)
        return (
          <Link key={notice.id} to="/notices" className="block">
            <Card className="border-l-4 border-l-accent">
              <p className="text-xs font-semibold text-primary mb-1">
                Pinned{author ? ` · ${author.first_name || author.display_name}` : ''}
              </p>
              <p className="text-sm text-text whitespace-pre-wrap line-clamp-3 [overflow-wrap:anywhere]">{notice.content}</p>
            </Card>
          </Link>
        )
      })}
    </section>
  )
}

function RemindersSummary({ householdId }: { householdId: string }) {
  const { data: tasks, isLoading } = useTasks(householdId)
  const { data: members = [] } = useHouseholdMembers(householdId)
  const { complete } = useCompleteTask(householdId)
  const createTask = useCreateTask(householdId)
  const [showCreate, setShowCreate] = useState(false)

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
        <div className="flex items-center gap-4">
          <button type="button" className="text-sm font-medium text-primary" onClick={() => setShowCreate(true)}>
            + Add
          </button>
          <Link to="/tasks" className="text-sm font-medium text-primary">View all</Link>
        </div>
      </div>

      {isLoading ? (
        <Skeleton count={2} />
      ) : pending.length === 0 ? (
        <Card>
          <p className="text-sm text-text-muted">All caught up!</p>
        </Card>
      ) : (
        <Card>
          <p className="text-sm text-text-muted mb-2">
            <span className="font-semibold text-text">{pending.length}</span> open
            {overdue.length > 0 && (
              <span className="text-error"> · {overdue.length} overdue</span>
            )}
          </p>
          <div>
            {pending.slice(0, 4).map((task) => {
              const late = !!task.due_date && task.due_date < todayStr
              return (
                <div key={task.id} className="flex items-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => complete(task)}
                    aria-label={`Mark "${task.title}" as done`}
                    className="w-11 h-11 -ml-2.5 flex items-center justify-center shrink-0"
                  >
                    <span className="w-6 h-6 rounded-full border-2 border-text/20" />
                  </button>
                  <Link to="/tasks" className="flex-1 min-w-0 flex items-center gap-2.5 py-2">
                    <PriorityDot priority={task.priority} />
                    <p className="flex-1 text-sm font-medium text-text truncate">{task.title}</p>
                    {task.due_date && (
                      <p className={`text-xs shrink-0 ${late ? 'text-error font-semibold' : 'text-text-muted'}`}>
                        {formatDueShort(task.due_date)}
                      </p>
                    )}
                  </Link>
                </div>
              )
            })}
          </div>
        </Card>
      )}

      <CreateReminderSheet
        open={showCreate}
        onClose={() => setShowCreate(false)}
        onSubmit={async (task) => {
          await createTask.mutateAsync(task)
          setShowCreate(false)
        }}
        isPending={createTask.isPending}
        members={members}
      />
    </section>
  )
}

type UpcomingItem = { date: Date; label: string; allDay: boolean; key: string; icon?: 'birthday' | 'memory' }

/** The next birthday (or day of remembrance) of each person, if it falls before `end`. */
function upcomingBirthdays(birthdays: Birthday[], today: Date, end: Date): UpcomingItem[] {
  const items: UpcomingItem[] = []
  for (const b of birthdays) {
    const date = [today.getFullYear(), today.getFullYear() + 1]
      .map((year) => birthdayInYear(b.birth_month, b.birth_day, year))
      .find((d) => d >= today && d < end)
    if (!date) continue
    items.push({
      date,
      label: b.deceased_on ? `In memory of ${b.person_name}` : `${b.person_name}'s Birthday`,
      icon: b.deceased_on ? 'memory' : 'birthday',
      allDay: true,
      key: `birthday-${b.id}`,
    })
  }
  return items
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
    const result: UpcomingItem[] = []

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

    result.push(...upcomingBirthdays(birthdays ?? [], today, end))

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
              <Link key={item.key} to="/calendar" className="flex items-center gap-2.5">
                <span className="text-xs font-medium text-primary shrink-0 w-20">
                  {item.allDay
                    ? formatOccurrenceDateOnly(item.date)
                    : formatOccurrenceDate(item.date)}
                </span>
                {item.icon === 'birthday' && <Cake size={16} strokeWidth={1.75} aria-hidden="true" className="shrink-0 text-accent" />}
                {item.icon === 'memory' && <Flame size={16} strokeWidth={1.75} aria-hidden="true" className="shrink-0 text-text-muted" />}
                <p className="flex-1 text-sm font-medium text-text truncate">{item.label}</p>
              </Link>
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
              <Link key={list.id} to="/lists/$listId" params={{ listId: list.id }} className="flex items-center gap-2.5">
                <PriorityDot priority={list.priority} />
                <p className="flex-1 text-sm font-medium text-text truncate">
                  {list.name || 'Untitled list'}
                </p>
                <p className="text-xs text-text-muted shrink-0">
                  {list.item_count > 0 ? `${list.checked_count}/${list.item_count}` : 'Empty'}
                </p>
              </Link>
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
