import { useLayoutEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { useAssistant, type ChatMessage, type Proposal } from '@/api/assistant'
import { ProposalCard } from './proposal-card'
import { Send } from 'lucide-react'
import { Mascot } from '@/components/ui'

const MAX_MESSAGE_CHARS = 4000
// Server-side transcript limits
const MAX_MESSAGES = 20
const MAX_TOTAL_CHARS = 24000
// ~4 lines of text-base (24px line height) plus vertical padding
const MAX_TEXTAREA_PX = 4 * 24 + 24

/** New proposals replace the unsaved card they correct, in place; everything else is appended. */
function mergeProposals(cards: Proposal[], incoming: Proposal[], savedIds: Set<string>): Proposal[] {
  const next = [...cards]
  for (const p of incoming) {
    const idx = p.replaces && !savedIds.has(p.replaces) ? next.findIndex((c) => c.id === p.replaces) : -1
    if (idx >= 0) next[idx] = p
    else next.push(p)
  }
  return next
}

/**
 * Drop the oldest turns until the transcript fits the server limits. Removes whole
 * user/assistant pairs so the transcript always starts with a user message; the
 * newest (user) message is always kept.
 */
function trimTranscript(messages: ChatMessage[]): ChatMessage[] {
  let start = 0
  let total = messages.reduce((n, m) => n + m.content.length, 0)
  const tooBig = () => messages.length - start > MAX_MESSAGES || total > MAX_TOTAL_CHARS
  while (tooBig() && start < messages.length - 1) {
    total -= messages[start].content.length
    start++
    // Keep dropping until the next message is a user message (completes the pair)
    while (start < messages.length - 1 && messages[start].role !== 'user') {
      total -= messages[start].content.length
      start++
    }
  }
  return start === 0 ? messages : messages.slice(start)
}

export function AssistantBox({ householdId }: { householdId: string }) {
  const assistant = useAssistant(householdId)
  const [text, setText] = useState('')
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [cards, setCards] = useState<Proposal[]>([])
  // A ref, not state: a card can be saved while a turn is in flight, and the merge must see it.
  const savedIds = useRef<Set<string>>(new Set())
  const cardsRef = useRef<Proposal[]>([])
  cardsRef.current = cards
  const [reply, setReply] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [trimmed, setTrimmed] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  const pending = assistant.isPending
  const canSend = !pending && text.trim().length > 0
  const hasConversation = messages.length > 0 || cards.length > 0 || !!reply || !!error

  // Grow with content up to ~4 lines, then scroll
  useLayoutEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_PX)}px`
  }, [text])

  function send() {
    const content = text.trim()
    if (!content || pending) return
    // A failed turn leaves its user message at the end; the next send replaces it, so
    // user messages never stack up.
    const last = messages[messages.length - 1]
    const base = last?.role === 'user' ? messages.slice(0, -1) : messages
    const full: ChatMessage[] = [...base, { role: 'user', content }]
    const transcript = trimTranscript(full)
    if (transcript !== full) setTrimmed(true)
    setMessages(transcript)
    setError(null)
    setReply(null)
    assistant.mutate(
      { messages: transcript },
      {
        onSuccess: (res) => {
          setMessages([...transcript, { role: 'assistant', content: res.assistant_content }])
          setReply(res.reply)
          setCards((prev) => mergeProposals(prev, res.proposals, savedIds.current))
          // Keep anything typed while the request was in flight
          setText((cur) => (cur.trim() === content ? '' : cur))
        },
        onError: (err) => {
          setError(err instanceof Error && err.message ? err.message : 'Something went wrong')
        },
      },
    )
  }

  function clear() {
    setMessages([])
    setCards([])
    savedIds.current = new Set()
    setReply(null)
    setError(null)
    setTrimmed(false)
    setText('')
    assistant.reset()
  }

  function markSaved(id: string) {
    savedIds.current.add(id)
  }

  function hasOtherUnsaved(id: string) {
    return cardsRef.current.some((c) => c.id !== id && !savedIds.current.has(c.id))
  }

  function dismiss(id: string) {
    setCards((prev) => prev.filter((c) => c.id !== id))
  }

  return (
    <section className="mb-6">
      <div className="rounded-[var(--radius-card)] border border-edge bg-surface focus-within:border-primary">
        <form
          className="flex items-end gap-2 p-2"
          onSubmit={(e) => {
            e.preventDefault()
            send()
          }}
        >
          <Mascot who="celeste" size={40} />
          <textarea
            ref={textareaRef}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                send()
              }
            }}
            rows={1}
            maxLength={MAX_MESSAGE_CHARS}
            enterKeyHint="send"
            placeholder="Tell Céleste what to note down…"
            aria-label="Ask Céleste, the assistant"
            className="flex-1 resize-none bg-transparent py-2 text-base leading-6 text-text placeholder:text-text-muted overflow-y-auto"
          />
          <button
            type="submit"
            disabled={!canSend}
            aria-label="Send"
            className="shrink-0 w-10 h-10 rounded-lg flex items-center justify-center bg-primary text-on-primary disabled:opacity-45 disabled:pointer-events-none"
          >
            {pending ? (
              <span className="w-4 h-4 border-2 border-on-primary/40 border-t-on-primary rounded-full animate-spin" />
            ) : (
              <Send size={18} strokeWidth={1.75} aria-hidden="true" />
            )}
          </button>
        </form>
      </div>

      <AnimatePresence initial={false}>
        {hasConversation && (
          <motion.div
            key="conversation"
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            className="overflow-hidden"
          >
            <div className="pt-3 space-y-3">
              {trimmed && (
                <p className="text-xs text-text-muted">Older messages were dropped</p>
              )}
              {pending && (
                <p className="text-sm text-text-muted animate-pulse">Céleste is thinking…</p>
              )}
              {!pending && reply && (
                <div className="bg-tint rounded-2xl px-4 py-3">
                  <p className="eyebrow mb-1">Céleste</p>
                  <p className="text-sm text-text whitespace-pre-wrap">{reply}</p>
                </div>
              )}
              {error && (
                <p className="text-sm text-error border border-error rounded-2xl px-4 py-2.5" role="alert">
                  {error}
                </p>
              )}

              <AnimatePresence initial={false}>
                {cards.map((p) => (
                  <motion.div
                    key={p.id}
                    layout
                    initial={{ opacity: 0, y: 12, scale: 0.97 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    exit={{ opacity: 0, x: -40, transition: { duration: 0.18 } }}
                    transition={{ type: 'spring', damping: 24, stiffness: 300 }}
                  >
                    <ProposalCard
                      proposal={p}
                      householdId={householdId}
                      onSaved={markSaved}
                      onDismiss={dismiss}
                      hasOtherUnsaved={hasOtherUnsaved}
                    />
                  </motion.div>
                ))}
              </AnimatePresence>

              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={clear}
                  disabled={pending}
                  className="text-sm font-medium text-text-muted px-2 py-1 disabled:opacity-50"
                >
                  Clear
                </button>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  )
}
