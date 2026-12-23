import { MessageCircle } from 'lucide-react'

interface CommentButtonProps {
  count: number
  onClick?: () => void
}

/** Speech-bubble button with count badge, used on task and event cards. */
export function CommentButton({ count, onClick }: CommentButtonProps) {
  return (
    <button
      type="button"
      onClick={(e) => { e.stopPropagation(); onClick?.() }}
      className="flex items-center gap-1 text-text-muted hover:text-primary transition-colors shrink-0"
      aria-label={count > 0 ? `View comments (${count})` : 'Add a comment'}
    >
      <MessageCircle size={16} strokeWidth={1.75} aria-hidden="true" />
      {count > 0 && (
        <span className="text-xs font-medium text-primary">{count}</span>
      )}
    </button>
  )
}
