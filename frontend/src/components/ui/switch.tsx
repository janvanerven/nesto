interface SwitchProps {
  checked: boolean
  onChange: (checked: boolean) => void
  label: string
  disabled?: boolean
}

export function Switch({ checked, onChange, label, disabled = false }: Readonly<SwitchProps>) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="shrink-0 min-w-[44px] min-h-[34px] flex items-center justify-end disabled:opacity-45"
    >
      <span
        className={`flex items-center w-[38px] h-[22px] p-[3px] rounded-full transition-colors ${
          checked ? 'bg-primary justify-end' : 'bg-edge justify-start'
        }`}
      >
        <span className={`w-4 h-4 rounded-full ${checked ? 'bg-on-primary' : 'bg-background'}`} />
      </span>
    </button>
  )
}
