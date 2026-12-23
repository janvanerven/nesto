import { type ButtonHTMLAttributes, forwardRef } from 'react'

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
type Size = 'sm' | 'md' | 'lg'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: Size
}

// One primary action per task; everything else is outlined or quiet.
const variantStyles: Record<Variant, string> = {
  primary: 'bg-primary text-on-primary border-transparent hover:bg-[color-mix(in_srgb,var(--color-primary)_86%,var(--color-text))]',
  secondary: 'bg-surface text-text border-edge hover:bg-tint',
  ghost: 'bg-transparent text-primary border-transparent hover:bg-tint',
  danger: 'bg-surface text-error border-error hover:bg-error/10',
}

const sizeStyles: Record<Size, string> = {
  sm: 'min-h-[34px] px-3 text-sm',
  md: 'min-h-[46px] px-4 text-[15px]',
  lg: 'min-h-[52px] px-6 text-base',
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ variant = 'primary', size = 'md', className = '', children, ...props }, ref) => {
    return (
      <button
        ref={ref}
        className={`
          inline-flex items-center justify-center gap-2 whitespace-nowrap
          font-bold rounded-[var(--radius-button)] border
          transition-colors duration-150 active:translate-y-px
          disabled:opacity-45 disabled:pointer-events-none
          ${variantStyles[variant]}
          ${sizeStyles[size]}
          ${className}
        `}
        {...props}
      >
        {children}
      </button>
    )
  },
)

Button.displayName = 'Button'
