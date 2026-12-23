import { describe, expect, it } from 'vitest'
import { parseAmount } from './money'

describe('parseAmount', () => {
  it.each([
    ['12', 1200], ['12,50', 1250], ['12.5', 1250], ['0,05', 5], ['1.234,56', 123456],
    ['1,234.56', 123456], ['1.234', 123400], [' 19.99 ', 1999], ['4.35', 435],
  ])('%s -> %i cents', (text, cents) => expect(parseAmount(text)).toBe(cents))

  it.each(['', 'abc', '-5', '0', '1e3', ',50'])('rejects %s', (text) => expect(parseAmount(text)).toBeNull())
})
