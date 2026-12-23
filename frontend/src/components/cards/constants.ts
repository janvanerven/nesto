import { TOWN_COLORS } from '@/utils/palette'

export const FORMATS = [
  { value: 'code128' as const, label: 'Code 128' },
  { value: 'ean13' as const, label: 'EAN-13' },
  { value: 'qr' as const, label: 'QR Code' },
  { value: 'code39' as const, label: 'Code 39' },
]

export const COLORS: readonly string[] = TOWN_COLORS
