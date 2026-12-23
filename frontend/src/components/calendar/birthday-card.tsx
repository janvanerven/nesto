import { Card } from '@/components/ui'
import type { Birthday } from '@/api/birthdays'

interface CalendarBirthdayCardProps {
  birthday: Birthday
  /** The calendar day this card is shown on */
  date: Date
  onClick: () => void
}

export function CalendarBirthdayCard({ birthday, date, onClick }: CalendarBirthdayCardProps) {
  // The age they reach on the day being viewed, whichever year that is
  let ageLabel = ''
  if (birthday.birth_year) {
    const turns = date.getFullYear() - birthday.birth_year
    if (turns >= 0) ageLabel = ` (turns ${turns})`
  }

  return (
    <Card
      interactive
      onClick={onClick}
      className="relative overflow-hidden border-l-4"
      style={{ borderLeftColor: 'var(--color-birthday)' }}
    >
      <div className="flex items-center gap-3">
        <span className="text-xl shrink-0">{'\u{1F382}'}</span>
        <div className="flex-1 min-w-0">
          <p className="font-semibold text-text">{birthday.person_name}'s Birthday{ageLabel}</p>
          <p className="text-sm text-text-muted mt-0.5">All day</p>
        </div>
      </div>
    </Card>
  )
}
