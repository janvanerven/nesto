import { Avatar } from '@/components/ui'
import type { HouseholdMember } from '@/api/households'

interface RotationPickerProps {
  members: HouseholdMember[]
  value: string[]
  onChange: (userIds: string[]) => void
}

/** Choose who takes turns on a repeating reminder (a chore). */
export function RotationPicker({ members, value, onChange }: RotationPickerProps) {
  if (members.length < 2) return null
  const toggle = (id: string) =>
    onChange(value.includes(id) ? value.filter((v) => v !== id) : [...value, id])

  return (
    <div>
      <label className="text-sm font-medium text-text-muted mb-2 block">Take turns</label>
      <div className="flex gap-3 overflow-x-auto py-1">
        {members.map((m) => {
          const turn = value.indexOf(m.id)
          return (
            <button
              key={m.id}
              type="button"
              aria-pressed={turn !== -1}
              onClick={() => toggle(m.id)}
              className={`relative flex flex-col items-center gap-1 min-w-[3.5rem] transition-all ${
                turn !== -1 ? 'opacity-100 scale-105' : 'opacity-50'
              }`}
            >
              <Avatar name={m.display_name} src={m.avatar_url} size="sm" ring={turn !== -1} />
              {turn !== -1 && (
                <span className="absolute -top-1 right-1 w-4 h-4 rounded-full bg-secondary text-white text-[0.6rem] font-bold flex items-center justify-center">
                  {turn + 1}
                </span>
              )}
              <span className="text-xs text-text-muted truncate max-w-[4rem]">
                {m.first_name || m.display_name.split(' ')[0]}
              </span>
            </button>
          )
        })}
      </div>
      <p className="text-xs text-text-muted mt-1">
        {value.length > 1
          ? 'Passes to the next person each time it is ticked off.'
          : 'Pick two or more people to share this chore.'}
      </p>
    </div>
  )
}
