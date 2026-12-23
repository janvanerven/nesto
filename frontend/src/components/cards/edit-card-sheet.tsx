import { useState, useEffect } from 'react'
import { Button, Input, BottomSheet, SheetTitle } from '@/components/ui'
import type { LoyaltyCard, LoyaltyCardUpdate } from '@/api/cards'
import { COLORS } from './constants'
import { CardLookFields, type BarcodeFormat } from './card-fields'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface EditCardSheetProps {
  card: LoyaltyCard | null
  open: boolean
  onClose: () => void
  onSubmit: (update: LoyaltyCardUpdate & { cardId: string }) => void
  onDelete: (cardId: string) => void
  isPending: boolean
}

export function EditCardSheet({ card, open, onClose, onSubmit, onDelete, isPending }: EditCardSheetProps) {
  const [storeName, setStoreName] = useState('')
  const [barcodeNumber, setBarcodeNumber] = useState('')
  const [barcodeFormat, setBarcodeFormat] = useState<BarcodeFormat>('code128')
  const [color, setColor] = useState(COLORS[0])
  const [confirmDelete, setConfirmDelete] = useState(false)

  useScrollLock(open)

  useEffect(() => {
    if (!card) return
    setStoreName(card.store_name)
    setBarcodeNumber(card.barcode_number)
    setBarcodeFormat(card.barcode_format as BarcodeFormat)
    setColor(card.color)
    setConfirmDelete(false)
  }, [card])

  if (!card) return null

  function handleSubmit(e: React.FormEvent): void {
    e.preventDefault()
    if (!card) return
    onSubmit({
      cardId: card.id,
      store_name: storeName.trim(),
      barcode_number: barcodeNumber.trim(),
      barcode_format: barcodeFormat as LoyaltyCardUpdate['barcode_format'],
      color,
    })
  }

  function handleDeleteClick(): void {
    if (!card) return
    if (confirmDelete) {
      onDelete(card.id)
    } else {
      setConfirmDelete(true)
    }
  }

  return (
    <BottomSheet open={open} onClose={onClose}>
      <SheetTitle onClose={onClose}>Edit card</SheetTitle>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Input
          label="Store name"
          value={storeName}
          onChange={(e) => setStoreName(e.target.value)}
          placeholder="e.g. Albert Heijn, Kruidvat"
        />

        <Input
          label="Barcode number"
          value={barcodeNumber}
          onChange={(e) => setBarcodeNumber(e.target.value)}
          placeholder="e.g. 2620012345678"
        />

        <CardLookFields format={barcodeFormat} onFormat={setBarcodeFormat} color={color} onColor={setColor} />

        <div className="flex gap-3">
          <Button type="submit" disabled={isPending || !storeName.trim() || !barcodeNumber.trim()} className="flex-1">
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
