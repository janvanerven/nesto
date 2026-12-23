import { afterSubmit } from '@/utils/submit'
import { useRef, useState } from 'react'
import { Button, Input, BottomSheet, SheetTitle } from '@/components/ui'
import type { LoyaltyCardCreate } from '@/api/cards'
import { COLORS } from './constants'
import { CardLookFields } from './card-fields'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface CreateCardSheetProps {
  open: boolean
  onClose: () => void
  onSubmit: (card: LoyaltyCardCreate) => void | Promise<unknown>
  isPending: boolean
}

export function CreateCardSheet({ open, onClose, onSubmit, isPending }: CreateCardSheetProps) {
  const nameRef = useRef<HTMLInputElement>(null)
  const [storeName, setStoreName] = useState('')
  const [barcodeNumber, setBarcodeNumber] = useState('')
  const [barcodeFormat, setBarcodeFormat] = useState<LoyaltyCardCreate['barcode_format']>('code128')
  const [color, setColor] = useState(COLORS[0])

  useScrollLock(open)

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!storeName.trim() || !barcodeNumber.trim()) return
    const result = onSubmit({
      store_name: storeName.trim(),
      barcode_number: barcodeNumber.trim(),
      barcode_format: barcodeFormat,
      color,
    })
    afterSubmit(result, () => {
      setStoreName('')
      setBarcodeNumber('')
      setBarcodeFormat('code128')
      setColor(COLORS[0])
    })
  }

  return (
    <BottomSheet open={open} onClose={onClose} onOpened={() => nameRef.current?.focus()}>
      <SheetTitle>New loyalty card</SheetTitle>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Input
          ref={nameRef}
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

        <Button type="submit" disabled={isPending || !storeName.trim() || !barcodeNumber.trim()}>
          {isPending ? 'Creating...' : 'Create card'}
        </Button>
      </form>
    </BottomSheet>
  )
}
