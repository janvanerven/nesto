/** Money is whole cents everywhere; these are the only places it becomes text. */

export function formatMoney(cents: number, currency: string): string {
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency }).format(cents / 100)
  } catch {
    return `${(cents / 100).toFixed(2)} ${currency}`
  }
}

/** "12,50", "12.5", "1.234,56" or "1,234.56" -> cents; null when it is not an amount. */
export function parseAmount(text: string): number | null {
  let s = text.trim().replace(/[\s'’]/g, '')
  if (!s || !/^\d[\d.,]*$/.test(s)) return null
  const last = Math.max(s.lastIndexOf(','), s.lastIndexOf('.'))
  if (last !== -1 && s.length - last - 1 <= 2) {
    // The last separator is the decimal mark; any before it group thousands
    s = s.slice(0, last).replace(/[.,]/g, '') + '.' + s.slice(last + 1)
  } else {
    s = s.replace(/[.,]/g, '')
  }
  const cents = Math.round(Number.parseFloat(s) * 100)
  return Number.isFinite(cents) && cents > 0 ? cents : null
}
