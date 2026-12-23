import { motion, type HTMLMotionProps } from 'framer-motion'
import { forwardRef } from 'react'

interface CardProps extends HTMLMotionProps<'div'> {
  interactive?: boolean
}

export const Card = forwardRef<HTMLDivElement, CardProps>(
  ({ interactive = false, className = '', children, ...props }, ref) => {
    return (
      <motion.div
        ref={ref}
        className={`
          bg-surface rounded-[var(--radius-card)] p-4
          border border-line
          ${interactive ? 'cursor-pointer hover:bg-tint transition-colors' : ''}
          ${className}
        `}
        {...props}
      >
        {children}
      </motion.div>
    )
  },
)

Card.displayName = 'Card'
