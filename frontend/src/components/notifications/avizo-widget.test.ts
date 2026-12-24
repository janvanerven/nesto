import { describe, expect, it } from 'vitest'
import { readMessage, widgetAddress } from './avizo-widget'

describe('readMessage', () => {
  it('reads a count and a height', () => {
    expect(readMessage({ avizo: { unread: 3, height: 300 } })).toEqual({ unread: 3, height: 302 })
  })
  it('keeps the height within bounds', () => {
    expect(readMessage({ avizo: { height: 5 } })).toEqual({ height: 122 })
    expect(readMessage({ avizo: { height: 99999 } })).toEqual({ height: 2002 })
  })
  it('reads close', () => expect(readMessage({ avizo: { close: true, unread: 2 } })).toEqual({ close: true }))
  it('never takes a count that is not a number', () => {
    expect(readMessage({ avizo: { unread: '7', height: NaN } })).toEqual({})
    expect(readMessage({ avizo: { unread: -2.5 } })).toEqual({ unread: 0 })
  })
  it.each([null, undefined, 'avizo', {}, { avizo: null }, { avizo: 'close' }, { source: 'celeste', type: 'ready' }])(
    'ignores %j',
    (data) => expect(readMessage(data)).toBeNull(),
  )
})

describe('widgetAddress', () => {
  it('says the mode, where Nesto is and its colours, after the #', () => {
    const address = new URL(
      widgetAddress('https://avizo.example.com', 'dark', 'https://nesto.example.com', { surface: 'rgb(38, 49, 33)', line: '' }),
    )
    expect(address.origin + address.pathname).toBe('https://avizo.example.com/widget')
    expect(address.search).toBe('')
    expect(Object.fromEntries(new URLSearchParams(address.hash.slice(1)))).toEqual({
      mode: 'dark',
      here: 'https://nesto.example.com',
      surface: 'rgb(38, 49, 33)',
    })
  })
})
