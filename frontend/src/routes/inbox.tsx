import { createFileRoute, Navigate, useNavigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { useInbox, useMarkInboxRead, type InboxItem } from '@/api/inbox'
import { Card } from '@/components/ui'

export const Route = createFileRoute('/inbox')({
  component: InboxPage,
})

function timeAgo(iso: string): string {
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (minutes < 1) return 'Just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  const days = Math.round(hours / 24)
  if (days < 7) return `${days} ${days === 1 ? 'day' : 'days'} ago`
  return new Date(iso).toLocaleDateString('en', { month: 'short', day: 'numeric' })
}

function InboxPage() {
  const auth = useAuth()
  const navigate = useNavigate()
  const { data: inbox, isLoading } = useInbox()
  const markRead = useMarkInboxRead()

  if (!auth.user) return <Navigate to="/login" />

  function open(item: InboxItem) {
    if (!item.read_at) markRead.mutate([item.id])
    // Stored links are in-app paths such as /tasks or /notices
    void navigate({ to: item.url.startsWith('/') ? item.url : '/' })
  }

  return (
    <div className="pb-4">
      <div className="flex items-center justify-between mt-2 mb-4">
        <h1 className="text-2xl font-extrabold text-text">Inbox</h1>
        {!!inbox?.unread && (
          <button onClick={() => markRead.mutate(undefined)} className="text-sm font-semibold text-primary">
            Mark all read
          </button>
        )}
      </div>

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => <div key={i} className="h-16 bg-surface rounded-[var(--radius-card)] animate-pulse" />)}
        </div>
      ) : !inbox?.items.length ? (
        <Card className="text-center py-8">
          <p className="font-semibold text-text">Nothing yet</p>
          <p className="text-sm text-text-muted mt-1">
            Reminders that are due, mentions and new notes on the Board show up here.
          </p>
        </Card>
      ) : (
        <ul className="space-y-2">
          {inbox.items.map((item) => (
            <li key={item.id}>
              <Card interactive onClick={() => open(item)} className="flex items-start gap-3">
                <span
                  aria-hidden
                  className={`mt-2 w-2 h-2 rounded-full shrink-0 ${item.read_at ? 'bg-transparent' : 'bg-primary'}`}
                />
                <div className="min-w-0 flex-1">
                  <p className={`text-text break-words ${item.read_at ? 'font-medium' : 'font-bold'}`}>
                    {item.title}
                    {!item.read_at && <span className="sr-only"> (unread)</span>}
                  </p>
                  {item.body && <p className="text-sm text-text-muted break-words">{item.body}</p>}
                  <p className="text-xs text-text-muted mt-1">{timeAgo(item.created_at)}</p>
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
