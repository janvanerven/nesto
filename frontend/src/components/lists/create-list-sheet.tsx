import { motion, AnimatePresence } from 'framer-motion'
import { afterSubmit } from '@/utils/submit'
import { useRef, useState } from 'react'
import { Button, Input } from '@/components/ui'
import { KindPicker } from './kind-picker'
import type { ListKind, ShoppingListCreate } from '@/api/lists'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface CreateListSheetProps {
  open: boolean
  onClose: () => void
  onSubmit: (list: ShoppingListCreate) => void | Promise<unknown>
  isPending: boolean
}

export function CreateListSheet({ open, onClose, onSubmit, isPending }: CreateListSheetProps) {
  const titleRef = useRef<HTMLInputElement>(null)
  const [name, setName] = useState('')
  const [priority, setPriority] = useState(3)
  const [kind, setKind] = useState<ListKind>('other')

  useScrollLock(open)

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    afterSubmit(onSubmit({ name: name.trim(), priority, kind }), () => {
      setName('')
      setPriority(3)
      setKind('other')
    })
  }

  const priorities = [
    { value: 1, label: 'Urgent', color: 'bg-priority-urgent' },
    { value: 2, label: 'High', color: 'bg-priority-high' },
    { value: 3, label: 'Normal', color: 'bg-priority-normal' },
    { value: 4, label: 'Low', color: 'bg-priority-low' },
  ]

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-[#10182066] z-40"
            onClick={onClose}
          />
          <motion.div
            initial={{ y: '100%' }}
            animate={{ y: 0 }}
            exit={{ y: '100%' }}
            transition={{ type: 'spring', damping: 25, stiffness: 300 }}
            onAnimationComplete={(def: { y?: string | number }) => {
              if (def.y === 0) titleRef.current?.focus()
            }}
            className="fixed bottom-0 left-0 right-0 bg-background border-t border-line rounded-t-3xl p-6 pb-[env(safe-area-inset-bottom)] z-50 max-w-lg mx-auto max-h-[85vh] overflow-y-auto"
          >
            <div className="w-10 h-1 bg-line rounded-full mx-auto mb-5" />
            <h2 className="text-xl font-bold text-text mb-4">New list</h2>

            <form onSubmit={handleSubmit} className="flex flex-col gap-4">
              <Input
                ref={titleRef}
                label="List name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Groceries, Birthday wishlist"
              />

              <KindPicker value={kind} onChange={setKind} />

              {/* Priority selector */}
              <div>
                <label className="text-sm font-bold text-text mb-2 block">Priority</label>
                <div className="flex gap-2">
                  {priorities.map((p) => (
                    <button
                      key={p.value}
                      type="button"
                      onClick={() => setPriority(p.value)}
                      className={`
                        flex-1 py-2 rounded-xl text-sm font-medium transition-colors
                        ${priority === p.value
                          ? `${p.color} text-on-primary`
                          : 'bg-surface text-text outline outline-1 -outline-offset-1 outline-edge'
                        }
                      `}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              </div>

              <Button type="submit" disabled={isPending}>
                {isPending ? 'Creating...' : 'Create list'}
              </Button>
            </form>
          </motion.div>
        </>
      )}
    </AnimatePresence>
  )
}
