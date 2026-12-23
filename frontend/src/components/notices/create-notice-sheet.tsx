import { useEffect, useState } from 'react'
import { Button, BottomSheet } from '@/components/ui'
import { useCreateNotice, usePatchNotice, type Notice } from '@/api/notices'
import { useScrollLock } from '@/utils/use-scroll-lock'

const MAX_CHARS = 500
const COUNTER_THRESHOLD = 400

interface CreateNoticeSheetProps {
  open: boolean
  onClose: () => void
  householdId: string
  /** When set, the sheet edits this note instead of posting a new one. */
  editing?: Notice | null
}

export function CreateNoticeSheet({ open, onClose, householdId, editing = null }: CreateNoticeSheetProps) {
  const [content, setContent] = useState('')
  const createNotice = useCreateNotice(householdId)
  const patchNotice = usePatchNotice(householdId)
  const isPending = createNotice.isPending || patchNotice.isPending

  useEffect(() => {
    if (open) setContent(editing?.content ?? '')
  }, [open, editing])

  useScrollLock(open)

  const charsLeft = MAX_CHARS - content.length
  const showCounter = content.length > COUNTER_THRESHOLD

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!content.trim()) return
    const done = {
      onSuccess: () => {
        setContent('')
        onClose()
      },
    }
    if (editing) patchNotice.mutate({ noticeId: editing.id, content: content.trim() }, done)
    else createNotice.mutate({ content: content.trim() }, done)
  }

  return (
    <BottomSheet open={open} onClose={onClose}>
      <h2 className="text-xl font-bold text-text mb-4">{editing ? 'Edit note' : 'Post a note'}</h2>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <div className="relative">
          <textarea
            autoFocus
            value={content}
            onChange={(e) => setContent(e.target.value.slice(0, MAX_CHARS))}
            rows={4}
            placeholder="Something for the household..."
            className="w-full px-4 py-3 rounded-[var(--radius-input)] border border-edge bg-surface text-text text-base placeholder:text-text-muted/50 transition-colors duration-200 resize-none"
          />
          {showCounter && (
            <span
              className={`absolute bottom-2 right-3 text-xs font-medium ${
                charsLeft <= 50 ? 'text-red-500' : 'text-orange-500'
              }`}
            >
              {charsLeft}
            </span>
          )}
        </div>

        <Button
          type="submit"
          disabled={!content.trim() || isPending}
        >
          {editing ? (isPending ? 'Saving...' : 'Save') : isPending ? 'Posting...' : 'Post note'}
        </Button>
      </form>
    </BottomSheet>
  )
}
