import { ChoiceChips, FieldLabel } from '@/components/ui'
import { FORMATS, COLORS } from './constants'
import type { LoyaltyCardCreate } from '@/api/cards'

export type BarcodeFormat = LoyaltyCardCreate['barcode_format']

/** Barcode format and colour: the part the create and edit sheets share. */
export function CardLookFields({ format, onFormat, color, onColor }: Readonly<{
  format: BarcodeFormat
  onFormat: (f: BarcodeFormat) => void
  color: string
  onColor: (c: string) => void
}>) {
  return (
    <>
      <ChoiceChips label="Barcode format" options={FORMATS} value={format} onChange={onFormat} />
      <div>
        <FieldLabel>Card colour</FieldLabel>
        <div className="flex gap-2 flex-wrap">
          {COLORS.map((c) => (
            <button
              key={c}
              type="button"
              aria-label={`Colour ${c}`}
              aria-pressed={color === c}
              onClick={() => onColor(c)}
              className={`w-9 h-9 rounded-full ${color === c ? 'ring-2 ring-offset-2 ring-primary ring-offset-background' : ''}`}
              style={{ backgroundColor: c }}
            />
          ))}
        </div>
      </div>
    </>
  )
}
