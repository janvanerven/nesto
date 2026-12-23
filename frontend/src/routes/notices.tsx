import { useState } from 'react'
import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { motion, AnimatePresence } from 'framer-motion'
import { useHouseholds, useHouseholdMembers, type HouseholdMember } from '@/api/households'
import { useCurrentUser } from '@/api/user'
import { useNotices, usePatchNotice, useDeleteNotice } from '@/api/notices'
import type { Notice } from '@/api/notices'
import { Avatar, Fab, EmptyState } from '@/components/ui'
import { CreateNoticeSheet } from '@/components/notices/create-notice-sheet'

export const Route = createFileRoute('/notices')({
  component: NoticeBoardPage,
})

const PAGE_SIZE = 20

function NoticeBoardPage() {
  const auth = useAuth()
  const { data: households } = useHouseholds()
  const { data: user } = useCurrentUser()
  const [visible, setVisible] = useState(PAGE_SIZE)
  const [sheetOpen, setSheetOpen] = useState(false)

  if (!auth.user) return <Navigate to="/login" />

  const household = households?.[0]
  if (!household) return null

  return (
    <NoticeBoard
      householdId={household.id}
      isOwner={household.role === 'owner'}
      currentUserId={user?.id ?? ''}
      limit={visible}
      onLoadMore={() => setVisible((v) => v + PAGE_SIZE)}
      sheetOpen={sheetOpen}
      onSheetOpen={() => setSheetOpen(true)}
      onSheetClose={() => setSheetOpen(false)}
    />
  )
}

function NoticeBoard({
  householdId,
  isOwner,
  currentUserId,
  limit,
  onLoadMore,
  sheetOpen,
  onSheetOpen,
  onSheetClose,
}: {
  householdId: string
  isOwner: boolean
  currentUserId: string
  limit: number
  onLoadMore: () => void
  sheetOpen: boolean
  onSheetOpen: () => void
  onSheetClose: () => void
}) {
  const { data: notices = [], isLoading } = useNotices(householdId, { limit, offset: 0 })
  const patchNotice = usePatchNotice(householdId)
  const deleteNotice = useDeleteNotice(householdId)
  const { data: members = [] } = useHouseholdMembers(householdId)
  const [editing, setEditing] = useState<Notice | null>(null)

  return (
    <div className="pb-4">
      <h1 className="text-2xl font-bold text-text mt-2 mb-4">Board</h1>

      {isLoading && (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-20 bg-surface rounded-[var(--radius-card)] animate-pulse" />
          ))}
        </div>
      )}

      {!isLoading && notices.length === 0 && (
        <EmptyState title="The board is empty" place="library">Pin a note for everyone at home. Tap + to write one.</EmptyState>
      )}

      <AnimatePresence initial={false}>
        {notices.map((notice) => (
          <NoticeCard
            key={notice.id}
            notice={notice}
            currentUserId={currentUserId}
            author={members.find((m) => m.id === notice.author_id)}
            canDelete={isOwner || notice.author_id === currentUserId}
            onEdit={() => setEditing(notice)}
            onPin={(pinned) => patchNotice.mutate({ noticeId: notice.id, pinned })}
            onDelete={() => void deleteNotice.undoable(notice.id, 'Note deleted')}
          />
        ))}
      </AnimatePresence>

      {notices.length === limit && (
        <button
          type="button"
          className="w-full py-3 text-sm text-primary font-medium rounded-xl hover:bg-primary/5 active:bg-primary/10 transition-colors"
          onClick={onLoadMore}
        >
          Load more
        </button>
      )}

      <Fab pulse={!isLoading && notices.length === 0} onClick={onSheetOpen} aria-label="Add notice">
        +
      </Fab>
      <CreateNoticeSheet
        open={sheetOpen || !!editing}
        onClose={() => {
          setEditing(null)
          onSheetClose()
        }}
        householdId={householdId}
        editing={editing}
      />
    </div>
  )
}

function NoticeCard({
  notice,
  currentUserId,
  author,
  canDelete,
  onEdit,
  onPin,
  onDelete,
}: {
  notice: Notice
  currentUserId: string
  author?: HouseholdMember
  canDelete: boolean
  onEdit: () => void
  onPin: (pinned: boolean) => void
  onDelete: () => void
}) {
  const [confirmDelete, setConfirmDelete] = useState(false)
  const isAuthor = notice.author_id === currentUserId
  const authorName = isAuthor ? 'You' : author ? author.first_name || author.display_name : 'Former member'
  const dateStr = new Date(notice.created_at).toLocaleDateString('en', {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  })

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      className={`bg-surface rounded-[var(--radius-card)] border border-line p-4 mb-3 ${notice.pinned ? 'border-l-4 border-l-accent' : ''}`}
    >
      <div className="flex items-center gap-2 mb-2">
        <Avatar name={author?.display_name ?? '?'} src={author?.avatar_url} size="sm" />
        <div className="flex-1 min-w-0">
          <p className="text-sm font-semibold text-text truncate">{authorName}</p>
          <p className="text-xs text-text-muted">
            {dateStr}{notice.updated_at ? ' · edited' : ''}{notice.pinned ? ' · Pinned' : ''}
          </p>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => onPin(!notice.pinned)}
            className={`p-1.5 rounded-full transition-colors ${notice.pinned ? 'text-primary' : 'text-text-muted hover:text-text'}`}
            aria-label={notice.pinned ? 'Unpin' : 'Pin'}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill={notice.pinned ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 17v5" />
              <path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z" />
            </svg>
          </button>
          {isAuthor && (
            <button
              type="button"
              onClick={onEdit}
              className="p-1.5 rounded-full text-text-muted hover:text-text transition-colors"
              aria-label="Edit"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z" />
              </svg>
            </button>
          )}
          {canDelete && (
            <button
              type="button"
              onClick={() => (confirmDelete ? onDelete() : setConfirmDelete(true))}
              onBlur={() => setConfirmDelete(false)}
              className={`p-1.5 rounded-full transition-colors ${confirmDelete ? 'text-error bg-tint' : 'text-text-muted hover:text-error'}`}
              aria-label={confirmDelete ? 'Tap again to delete' : 'Delete'}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M3 6h18M19 6l-1 14H6L5 6M8 6V4h8v2" />
              </svg>
            </button>
          )}
        </div>
      </div>
      {/* Keep the author's line breaks; break long unbroken text so it cannot push the buttons away */}
      <p className="text-text text-sm leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">{notice.content}</p>
    </motion.div>
  )
}
