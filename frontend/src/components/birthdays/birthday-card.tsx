import { Link } from '@tanstack/react-router'
import { Card } from '@/components/ui'
import type { Birthday } from '@/api/birthdays'
import type { Person } from '@/api/contacts'
import { lifeSpan } from '@/utils/contacts'
import { Cake, Flame } from 'lucide-react'

interface BirthdayCardProps {
  birthday: Birthday
  onClick: () => void
  /** The contact behind this birthday; the "Open contact" link shows only when set. */
  contact?: Person
  /** Opens the person sheet for a contact without an address. */
  onOpenPerson?: (person: Person) => void
}

const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]

export function BirthdayCard({ birthday, onClick, contact, onOpenPerson }: Readonly<BirthdayCardProps>) {
  const dateLabel = `${MONTH_NAMES[birthday.birth_month - 1]} ${birthday.birth_day}`

  // age from API is current age. On the birthday itself, it's the age they just turned.
  // "Turns N" = the age they'll turn on their next birthday = age + 1.
  // On the birthday day itself, show "Turns {age} today!" (the age they just turned).
  const today = new Date()
  const isBirthdayToday = today.getMonth() + 1 === birthday.birth_month && today.getDate() === birthday.birth_day
  const turnsLabel = birthday.age !== null
    ? (isBirthdayToday ? `Turns ${birthday.age} today!` : `Turns ${birthday.age + 1}`)
    : null

  if (birthday.deceased_on) {
    const span = lifeSpan(birthday)
    return (
      <Card interactive onClick={onClick}>
        <div className="flex items-center gap-3">
          <span className="mark" style={{ color: 'var(--color-text-muted)' }}><Flame size={20} strokeWidth={1.75} aria-hidden="true" /></span>
          <div className="flex-1 min-w-0">
            <p className="font-semibold text-text truncate">{birthday.person_name}</p>
            <p className="text-sm text-text-muted mt-0.5">
              {span}
              {birthday.age !== null && ` · reached ${birthday.age}`}
            </p>
            <p className="text-sm text-text-muted">Birthday {dateLabel}</p>
            {contact && <OpenContactLink contact={contact} onOpenPerson={onOpenPerson} />}
          </div>
        </div>
      </Card>
    )
  }

  return (
    <Card
      interactive
      onClick={onClick}
      className="relative overflow-hidden border-l-4"
      style={{ borderLeftColor: 'var(--color-birthday)' }}
    >
      <div className="flex items-center gap-3">
        <span className="mark" style={{ color: 'var(--color-birthday)' }}><Cake size={20} strokeWidth={1.75} aria-hidden="true" /></span>
        <div className="flex-1 min-w-0">
          <p className="font-semibold text-text truncate">{birthday.person_name}</p>
          <p className="text-sm text-text-muted mt-0.5">{dateLabel}</p>
          {turnsLabel && (
            <span
              className="inline-block mt-1.5 px-2 py-0.5 rounded-md text-xs font-medium"
              style={{ backgroundColor: 'color-mix(in srgb, var(--color-birthday) 15%, transparent)', color: 'var(--color-birthday)' }}
            >
              {turnsLabel}
            </span>
          )}
          {contact && <OpenContactLink contact={contact} onOpenPerson={onOpenPerson} />}
        </div>
        {birthday.age !== null && (
          <span
            className="shrink-0 px-2.5 py-1 rounded-md text-xs font-bold"
            style={{ backgroundColor: 'color-mix(in srgb, var(--color-birthday) 15%, transparent)', color: 'var(--color-birthday)' }}
          >
            {birthday.age}
          </span>
        )}
      </div>
    </Card>
  )
}

function OpenContactLink({ contact, onOpenPerson }: { contact: Person; onOpenPerson?: (person: Person) => void }) {
  const cls = 'block mt-1.5 text-sm font-semibold text-primary'
  // The card itself opens the birthday editor, so keep this tap to the link.
  const stop = (e: React.MouseEvent) => e.stopPropagation()
  if (contact.address_id) {
    return (
      <Link to="/contacts/$addressId" params={{ addressId: contact.address_id }} onClick={stop} className={cls}>
        Open contact →
      </Link>
    )
  }
  return (
    <button
      type="button"
      onClick={(e) => {
        stop(e)
        onOpenPerson?.(contact)
      }}
      className={cls}
    >
      Open contact →
    </button>
  )
}
