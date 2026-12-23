import type { ReactNode } from 'react'
import { X } from 'lucide-react'
import { Avatar } from './avatar'

/** Heading of a sheet, with a close button when `onClose` is given. */
export function SheetTitle({ children, onClose }: Readonly<{ children: ReactNode; onClose?: () => void }>) {
  return (
    <div className="flex items-center justify-between mb-4">
      <h2 className="text-xl font-bold text-text">{children}</h2>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="p-1.5 -mr-1.5 rounded-lg text-text-muted hover:bg-tint transition-colors"
        >
          <X size={20} strokeWidth={1.75} aria-hidden="true" />
        </button>
      )}
    </div>
  )
}

export function FieldLabel({ children }: Readonly<{ children: ReactNode }>) {
  return <p className="text-sm font-bold text-text mb-2">{children}</p>
}

interface ChoiceChipsProps<T> {
  label?: string
  options: readonly { value: T; label: string; color?: string }[]
  value: T
  onChange: (value: T) => void
  /** Chips share the full width instead of wrapping. */
  fill?: boolean
}

/** Pick one of a few options. The chosen chip is filled, the others outlined. */
export function ChoiceChips<T extends string | number | null>({
  label, options, value, onChange, fill = false,
}: Readonly<ChoiceChipsProps<T>>) {
  return (
    <div>
      {label && <FieldLabel>{label}</FieldLabel>}
      <div className={`flex gap-2 ${fill ? '' : 'flex-wrap'}`}>
        {options.map((o) => {
          const chosen = value === o.value
          return (
            <button
              key={o.label}
              type="button"
              aria-pressed={chosen}
              onClick={() => onChange(o.value)}
              className={`
                min-h-[34px] px-3 rounded-md text-sm font-medium transition-colors
                ${fill ? 'flex-1' : ''}
                ${chosen
                  ? `${o.color ?? 'bg-primary'} text-on-primary`
                  : 'bg-surface text-text outline outline-1 -outline-offset-1 outline-edge hover:bg-tint'}
              `}
            >
              {o.label}
            </button>
          )
        })}
      </div>
    </div>
  )
}

interface Member {
  id: string
  display_name: string
  first_name?: string | null
  avatar_url?: string | null
}

/** Choose one household member, or nobody by tapping the chosen one again. */
export function MemberPicker({ label, members, value, onChange }: Readonly<{
  label: string
  members: readonly Member[]
  value: string | null
  onChange: (id: string | null) => void
}>) {
  if (members.length === 0) return null
  return (
    <div>
      <FieldLabel>{label}</FieldLabel>
      <div className="flex gap-3 overflow-x-auto py-1">
        {members.map((m) => (
          <button
            key={m.id}
            type="button"
            aria-pressed={value === m.id}
            onClick={() => onChange(value === m.id ? null : m.id)}
            className={`flex flex-col items-center gap-1 min-w-[3.5rem] transition-opacity ${
              value === m.id ? 'opacity-100' : 'opacity-50'
            }`}
          >
            <Avatar name={m.display_name} src={m.avatar_url} size="md" />
            <span className={`text-xs truncate w-full text-center ${value === m.id ? 'font-bold text-text' : 'text-text-muted'}`}>
              {m.first_name || m.display_name.split(' ')[0]}
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}

/** A labelled date or time input in the system's control style. */
export function DateField({ label, value, onChange, type = 'date', ...rest }: Readonly<{
  label: string
  value: string
  onChange: (value: string) => void
  type?: 'date' | 'time'
  min?: string
  max?: string
  required?: boolean
}>) {
  return (
    <label className="flex flex-col gap-1.5 flex-1 min-w-0">
      <span className="text-sm font-bold text-text">{label}</span>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-[46px] px-3 rounded-[var(--radius-input)] border border-edge bg-surface text-text text-base"
        {...rest}
      />
    </label>
  )
}

export const RECURRENCE_OPTIONS = [
  { label: 'None', value: null },
  { label: 'Daily', value: 'daily' },
  { label: 'Weekly', value: 'weekly' },
  { label: 'Monthly', value: 'monthly' },
  { label: 'Yearly', value: 'yearly' },
] as const

const UNITS: Record<string, string> = { daily: 'day', weekly: 'week', monthly: 'month', yearly: 'year' }

/** "Repeat" chips with an "every N weeks" line once a rule is chosen. */
export function RepeatField({ rule, interval, onChange }: Readonly<{
  rule: string | null
  interval: number
  onChange: (rule: string | null, interval: number) => void
}>) {
  return (
    <div>
      <ChoiceChips label="Repeat" options={RECURRENCE_OPTIONS} value={rule} onChange={(r) => onChange(r, 1)} />
      {rule && (
        <label className="flex items-center gap-2 mt-3 text-sm text-text-muted">
          <span>Every</span>
          <input
            type="number"
            min={1}
            max={99}
            value={interval}
            onChange={(e) => onChange(rule, Math.max(1, Number.parseInt(e.target.value, 10) || 1))}
            className="w-14 h-[34px] px-2 rounded-md border border-edge bg-surface text-text text-base text-center"
          />
          <span>{UNITS[rule] ?? 'year'}{interval === 1 ? '' : 's'}</span>
        </label>
      )}
    </div>
  )
}

export const PRIORITY_OPTIONS = [
  { value: 1, label: 'Urgent', color: 'bg-priority-urgent' },
  { value: 2, label: 'High', color: 'bg-priority-high' },
  { value: 3, label: 'Normal', color: 'bg-priority-normal' },
  { value: 4, label: 'Low', color: 'bg-priority-low' },
] as const
