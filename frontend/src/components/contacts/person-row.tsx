import type { Person } from '@/api/contacts'
import { formatBirthday, lifeSpan } from '@/utils/contacts'
import { Cake } from 'lucide-react'

/** onEdit makes the name line a button that opens the person for editing. */
export function PersonRow({ person, onEdit }: { person: Person; onEdit?: () => void }) {
  const birthday = formatBirthday(person, true)
  const span = lifeSpan(person)
  return (
    <div className="py-3 border-t border-line first:border-t-0 first:pt-0 last:pb-0">
      <button
        type="button"
        onClick={onEdit}
        disabled={!onEdit}
        className="w-full flex items-center justify-between gap-3 text-left disabled:cursor-default"
      >
        <span className="font-semibold text-text truncate">{person.name}</span>
        {span ? (
          <span className="shrink-0 text-sm text-text-muted">
            {span}
            {person.age !== null && ` (${person.age})`}
          </span>
        ) : birthday && (
          <span className="shrink-0 text-sm text-text-muted">
            <Cake size={14} strokeWidth={1.75} aria-hidden="true" className="inline -mt-0.5" /> {birthday}
            {person.age !== null && ` (${person.age})`}
          </span>
        )}
      </button>
      {(person.phone || person.email) && (
        <p className="text-sm mt-0.5 break-words">
          {person.phone && (
            <a href={`tel:${person.phone}`} className="text-primary">
              {person.phone}
            </a>
          )}
          {person.phone && person.email && <span className="text-text-muted"> · </span>}
          {person.email && (
            <a href={`mailto:${person.email}`} className="text-primary">
              {person.email}
            </a>
          )}
        </p>
      )}
      {person.notes && (
        <p className="mt-2 rounded-xl bg-tint px-3 py-2 text-sm text-text whitespace-pre-wrap">
          {person.notes}
        </p>
      )}
    </div>
  )
}
