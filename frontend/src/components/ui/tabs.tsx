interface TabsProps<T extends string> {
  options: readonly { key: T; label: string }[]
  value: T
  onChange: (key: T) => void
  className?: string
  /** Spread the tabs over the full width. */
  fill?: boolean
}

/** Underlined tabs: the one way to switch between views or filters of a page. */
export function Tabs<T extends string>({ options, value, onChange, className = '', fill = false }: Readonly<TabsProps<T>>) {
  return (
    <div className={`flex gap-5 border-b border-line ${className}`}>
      {options.map((o) => (
        <button
          key={o.key}
          type="button"
          aria-pressed={value === o.key}
          onClick={() => onChange(o.key)}
          className={`
            min-h-[46px] px-0.5 -mb-px text-[15px] font-bold border-b-2 transition-colors
            ${fill ? 'flex-1' : ''}
            ${value === o.key ? 'text-primary border-primary' : 'text-text-muted border-transparent hover:text-text'}
          `}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}
