import { Card } from '@/components/ui'
import type { Birthday } from '@/api/birthdays'
import { Cake, Flame } from 'lucide-react'

interface CalendarBirthdayCardProps {
  birthday: Birthday
  /** The calendar day this card is shown on */
  date: Date
  onClick: () => void
  /** Shown on the anniversary of the day the person passed away. */
  passing?: boolean
}

export function CalendarBirthdayCard({ birthday, date, onClick, passing = false }: Readonly<CalendarBirthdayCardProps>) {
  if (birthday.deceased_on) return <RemembranceCard birthday={birthday} date={date} onClick={onClick} passing={passing} />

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
        <span className="mark" style={{ color: 'var(--color-birthday)' }}><Cake size={20} strokeWidth={1.75} aria-hidden="true" /></span>
        <div className="flex-1 min-w-0">
          <p className="font-semibold text-text">{birthday.person_name}'s Birthday{ageLabel}</p>
          <p className="text-sm text-text-muted mt-0.5">All day</p>
        </div>
      </div>
    </Card>
  )
}

/** A quiet card for someone who has passed away: no cake, no "turns". */
function RemembranceCard({ birthday, date, onClick, passing }: Readonly<Required<CalendarBirthdayCardProps>>) {
  const passedYear = Number(birthday.deceased_on!.slice(0, 4))
  let detail: string
  if (passing) {
    const years = date.getFullYear() - passedYear
    detail = `Passed away ${years} year${years === 1 ? '' : 's'} ago today`
  } else if (birthday.birth_year && date.getFullYear() >= passedYear) {
    detail = `Birthday · would have turned ${date.getFullYear() - birthday.birth_year}`
  } else {
    detail = 'Birthday'
  }

  return (
    <Card interactive onClick={onClick}>
      <div className="flex items-center gap-3">
        <span className="mark" style={{ color: 'var(--color-text-muted)' }}><Flame size={20} strokeWidth={1.75} aria-hidden="true" /></span>
        <div className="flex-1 min-w-0">
          <p className="font-semibold text-text">In memory of {birthday.person_name}</p>
          <p className="text-sm text-text-muted mt-0.5">{detail}</p>
        </div>
      </div>
    </Card>
  )
}
