import { afterSubmit } from '@/utils/submit'
import { useEffect, useRef, useState } from 'react'
import { Button, BottomSheet, SheetTitle } from '@/components/ui'
import type { BirthdayCreate } from '@/api/birthdays'
import { BirthdayFormFields, MAX_DAYS } from './birthday-form'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface CreateBirthdaySheetProps {
  open: boolean
  onClose: () => void
  onSubmit: (birthday: BirthdayCreate) => void | Promise<unknown>
  isPending: boolean
  /** Prefill applied when the sheet opens; changes while open are ignored. */
  initialValues?: Partial<BirthdayCreate>
}

export function CreateBirthdaySheet({ open, onClose, onSubmit, isPending, initialValues }: CreateBirthdaySheetProps) {
  const nameRef = useRef<HTMLInputElement>(null)
  const [personName, setPersonName] = useState('')
  const [birthMonth, setBirthMonth] = useState(1)
  const [birthDay, setBirthDay] = useState(1)
  const [birthYearStr, setBirthYearStr] = useState('')
  const [yearError, setYearError] = useState<string | null>(null)

  useScrollLock(open)

  // Prefill when the sheet opens with initialValues (no-op otherwise)
  useEffect(() => {
    if (!open || !initialValues) return
    const month = Number.isInteger(initialValues.birth_month)
      && initialValues.birth_month! >= 1 && initialValues.birth_month! <= 12
      ? initialValues.birth_month!
      : 1
    const day = Number.isInteger(initialValues.birth_day) && initialValues.birth_day! >= 1
      ? Math.min(initialValues.birth_day!, MAX_DAYS[month])
      : 1
    setPersonName(initialValues.person_name ?? '')
    setBirthMonth(month)
    setBirthDay(day)
    setBirthYearStr(initialValues.birth_year != null ? String(initialValues.birth_year) : '')
    setYearError(null)
  }, [open])

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!personName.trim()) return
    const birthYear = birthYearStr.trim() ? parseInt(birthYearStr.trim(), 10) : null
    if (birthYear !== null && (isNaN(birthYear) || birthYear < 1900 || birthYear > new Date().getFullYear())) {
      setYearError(`Enter a year between 1900 and ${new Date().getFullYear()}`)
      return
    }
    setYearError(null)
    const result = onSubmit({
      person_name: personName.trim(),
      birth_month: birthMonth,
      birth_day: birthDay,
      birth_year: birthYear,
    })
    afterSubmit(result, () => {
      setPersonName('')
      setBirthMonth(1)
      setBirthDay(1)
      setBirthYearStr('')
    })
  }

  return (
    <BottomSheet open={open} onClose={onClose} onOpened={() => nameRef.current?.focus()}>
      <SheetTitle>Add birthday</SheetTitle>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <BirthdayFormFields
          personName={personName}
          setPersonName={setPersonName}
          birthMonth={birthMonth}
          setBirthMonth={setBirthMonth}
          birthDay={birthDay}
          setBirthDay={setBirthDay}
          birthYearStr={birthYearStr}
          setBirthYearStr={setBirthYearStr}
          yearError={yearError}
          nameRef={nameRef}
        />

        <Button type="submit" disabled={isPending || !personName.trim()}>
          {isPending ? 'Adding...' : 'Add birthday'}
        </Button>
      </form>
    </BottomSheet>
  )
}
