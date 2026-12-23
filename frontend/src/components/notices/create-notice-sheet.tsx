import { useEffect, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { Button } from '@/components/ui'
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
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/30 z-40"
            onClick={onClose}
          />
          <motion.div
            initial={{ y: '100%' }}
            animate={{ y: 0 }}
            exit={{ y: '100%' }}
            transition={{ type: 'spring', damping: 25, stiffness: 300 }}
            className="fixed bottom-0 left-0 right-0 bg-surface rounded-t-3xl p-6 pb-[env(safe-area-inset-bottom)] z-50 max-w-lg mx-auto max-h-[85vh] overflow-y-auto"
          >
            <div className="w-12 h-1.5 bg-text/10 rounded-full mx-auto mb-6" />
            <h2 className="text-xl font-bold text-text mb-4">{editing ? 'Edit note' : 'Post a note'}</h2>

            <form onSubmit={handleSubmit} className="flex flex-col gap-4">
              <div className="relative">
                <textarea
                  autoFocus
                  value={content}
                  onChange={(e) => setContent(e.target.value.slice(0, MAX_CHARS))}
                  rows={4}
                  placeholder="Something for the household..."
                  className="w-full px-4 py-3 rounded-[var(--radius-input)] border-2 border-text/10 bg-surface text-text text-base placeholder:text-text-muted/50 focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20 transition-all duration-200 resize-none"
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
          </motion.div>
        </>
      )}
    </AnimatePresence>
  )
}
