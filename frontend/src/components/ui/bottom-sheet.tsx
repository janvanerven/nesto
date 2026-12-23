import type { ReactNode } from 'react'
import { motion, AnimatePresence } from 'framer-motion'

interface BottomSheetProps {
  readonly open: boolean
  readonly onClose: () => void
  readonly children: ReactNode
  /** Opened on top of another sheet: layers above it so the lower one is covered. */
  readonly stacked?: boolean
  /** Called once the sheet has slid in: the place to focus the first field. */
  readonly onOpened?: () => void
  /** Nearly full height, for content that scrolls by itself and runs to the edges. */
  readonly tall?: boolean
  /** Keep the content, out of sight, while the sheet is closed. */
  readonly keepMounted?: boolean
}

export function BottomSheet({ open, onClose, children, stacked = false, onOpened, tall = false, keepMounted = false }: BottomSheetProps) {
  const size = tall ? 'pt-6 h-[92dvh] flex flex-col overflow-hidden' : 'p-6 max-h-[85vh] overflow-y-auto'
  return (
    <AnimatePresence>
      {(open || keepMounted) && (
        <>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: open ? 1 : 0 }}
            exit={{ opacity: 0 }}
            className={`fixed inset-0 bg-[#10182066] ${stacked ? 'z-[60]' : 'z-40'} ${open ? '' : 'pointer-events-none'}`}
            onClick={onClose}
          />
          <motion.div
            initial={{ y: '100%' }}
            animate={open ? { y: 0, visibility: 'visible' } : { y: '100%', transitionEnd: { visibility: 'hidden' } }}
            exit={{ y: '100%' }}
            transition={{ type: 'spring', damping: 25, stiffness: 300 }}
            onAnimationComplete={(def: { y?: string | number }) => {
              if (def.y === 0) onOpened?.()
            }}
            className={`fixed bottom-0 left-0 right-0 bg-background border-t border-line rounded-t-3xl ${size} pb-[env(safe-area-inset-bottom)] ${stacked ? 'z-[70]' : 'z-50'} max-w-lg mx-auto`}
          >
            <div className="w-10 h-1 bg-line rounded-full mx-auto mb-5 shrink-0" />
            {children}
          </motion.div>
        </>
      )}
    </AnimatePresence>
  )
}
