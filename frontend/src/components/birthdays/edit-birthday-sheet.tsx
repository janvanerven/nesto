import { useState, useEffect } from 'react'
import { Button, BottomSheet, SheetTitle } from '@/components/ui'
import type { Birthday, BirthdayUpdate } from '@/api/birthdays'
import { BirthdayFormFields, PassedAwayField } from './birthday-form'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface EditBirthdaySheetProps {
  birthday: Birthday | null
  open: boolean
  onClose: () => void
  onSubmit: (update: BirthdayUpdate & { birthdayId: string }) => void
  onDelete: (birthdayId: string) => void
  isPending: boolean
}

export function EditBirthdaySheet({ birthday, open, onClose, onSubmit, onDelete, isPending }: EditBirthdaySheetProps) {
  const [personName, setPersonName] = useState('')
  const [birthMonth, setBirthMonth] = useState(1)
  const [birthDay, setBirthDay] = useState(1)
  const [birthYearStr, setBirthYearStr] = useState('')
  const [yearError, setYearError] = useState<string | null>(null)
  const [deceasedOn, setDeceasedOn] = useState('')
  const [confirmDelete, setConfirmDelete] = useState(false)

  useScrollLock(open)

  // Reset form when a different birthday is opened, or when sheet closes
  useEffect(() => {
    if (!open) {
      setConfirmDelete(false)
      return
    }
    if (!birthday) return
    setPersonName(birthday.person_name)
    setBirthMonth(birthday.birth_month)
    setBirthDay(birthday.birth_day)
    setBirthYearStr(birthday.birth_year?.toString() ?? '')
    setDeceasedOn(birthday.deceased_on ?? '')
    setYearError(null)
    setConfirmDelete(false)
  }, [open, birthday?.id])

  if (!birthday) return null

  function handleSubmit(e: React.FormEvent): void {
    e.preventDefault()
    if (!birthday) return
    const birthYear = birthYearStr.trim() ? parseInt(birthYearStr.trim(), 10) : null
    if (birthYear !== null && (isNaN(birthYear) || birthYear < 1900 || birthYear > new Date().getFullYear())) {
      setYearError(`Enter a year between 1900 and ${new Date().getFullYear()}`)
      return
    }
    setYearError(null)
    onSubmit({
      birthdayId: birthday.id,
      person_name: personName.trim(),
      birth_month: birthMonth,
      birth_day: birthDay,
      birth_year: birthYear,
      deceased_on: deceasedOn || null,
    })
  }

  function handleDeleteClick(): void {
    if (!birthday) return
    if (confirmDelete) {
      onDelete(birthday.id)
    } else {
      setConfirmDelete(true)
    }
  }

  return (
    <BottomSheet open={open} onClose={onClose}>
      <SheetTitle onClose={onClose}>Edit birthday</SheetTitle>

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
        />
        <PassedAwayField key={birthday.id} value={deceasedOn} onChange={setDeceasedOn} />

        <div className="flex gap-3">
          <Button type="submit" disabled={isPending || !personName.trim()} className="flex-1">
            {isPending ? 'Saving...' : 'Save changes'}
          </Button>
          <Button
            type="button"
            variant={confirmDelete ? 'danger' : 'ghost'}
            onClick={handleDeleteClick}
            disabled={isPending}
          >
            {confirmDelete ? 'Confirm' : 'Delete'}
          </Button>
        </div>
      </form>
    </BottomSheet>
  )
}
