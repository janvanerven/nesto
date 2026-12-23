import { forwardRef, useId, type InputHTMLAttributes } from 'react'

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string
  error?: string
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, error, className = '', id, ...props }, ref) => {
    // useId() generates a stable, collision-safe ID across concurrent renders
    const generatedId = useId()
    const inputId = id || generatedId

    return (
      <div className="flex flex-col gap-1.5">
        {label && (
          <label htmlFor={inputId} className="text-sm font-bold text-text">
            {label}
          </label>
        )}
        <input
          ref={ref}
          id={inputId}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${inputId}-error` : undefined}
          className={`
            h-[46px] px-3 rounded-[var(--radius-input)]
            border ${error ? 'border-error' : 'border-edge'}
            bg-surface text-text text-base
            placeholder:text-text-muted
            transition-colors duration-150
            ${className}
          `}
          {...props}
        />
        {error && <p id={`${inputId}-error`} className="text-[13px] text-error">{error}</p>}
      </div>
    )
  },
)

Input.displayName = 'Input'
