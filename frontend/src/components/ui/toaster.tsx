import { AnimatePresence, motion } from 'framer-motion'
import { useToastStore } from '@/stores/toast-store'

/** App-wide toasts. Sits above the bottom nav and above open sheets. */
export function Toaster() {
  const toasts = useToastStore((s) => s.toasts)
  const dismiss = useToastStore((s) => s.dismiss)

  return (
    <div
      className="fixed inset-x-0 bottom-20 z-[100] flex flex-col items-center gap-2 px-4 pointer-events-none"
      role="status"
      aria-live="polite"
    >
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.button
            key={t.id}
            type="button"
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 16 }}
            onClick={() => dismiss(t.id)}
            className={`pointer-events-auto max-w-sm w-full text-left rounded-xl px-4 py-3 text-sm font-medium shadow-lg break-words ${
              t.kind === 'error' ? 'bg-accent text-white' : 'bg-text text-background'
            }`}
          >
            {t.message}
          </motion.button>
        ))}
      </AnimatePresence>
    </div>
  )
}
