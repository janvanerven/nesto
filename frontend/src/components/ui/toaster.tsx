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
          <motion.div
            key={t.id}
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 16 }}
            className={`pointer-events-auto max-w-sm w-full flex items-center rounded-xl text-sm shadow-lg border ${
              t.kind === 'error' ? 'bg-surface text-error border-error' : 'bg-text text-background border-transparent'
            }`}
          >
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              className="flex-1 min-w-0 text-left px-4 py-3 break-words"
            >
              {t.message}
            </button>
            {t.action && (
              <button
                type="button"
                onClick={() => {
                  t.action?.run()
                  dismiss(t.id)
                }}
                className="shrink-0 px-4 py-3 font-bold underline underline-offset-2"
              >
                {t.action.label}
              </button>
            )}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}
