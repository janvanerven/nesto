import { beforeEach, describe, expect, it, vi } from 'vitest'
import { goStraight, opened, rememberPage, signedIn, signedOut, wantedPage } from './straight'

const storage = () => {
  const kept = new Map<string, string>()
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  }
}
const leave = vi.fn()
const open = (path: string) => {
  const { href, pathname, search } = new URL(path, 'https://nesto.example.com')
  vi.stubGlobal('location', { href, pathname, search })
  opened()
}

beforeEach(() => {
  leave.mockClear()
  const self = {}
  vi.stubGlobal('window', { self, top: self })
  vi.stubGlobal('localStorage', storage())
  vi.stubGlobal('sessionStorage', storage())
  open('/')
})

describe('going straight to single sign-on', () => {
  it('leaves once, and stays when nobody came back signed in', () => {
    expect(goStraight(leave)).toBe(true)
    expect(leave).toHaveBeenCalledOnce()
    expect(goStraight(leave)).toBe(false)
    signedIn()
    expect(goStraight(leave)).toBe(true)
  })
  it('stays after signing out, in a new tab too, until the next sign-in', () => {
    signedOut()
    vi.stubGlobal('sessionStorage', storage())
    expect(goStraight(leave)).toBe(false)
    signedIn()
    expect(goStraight(leave)).toBe(true)
  })
  it('stays when the address asked for the page, also after the router dropped that', () => {
    open('/?signin=manual')
    open('/login')
    expect(goStraight(leave)).toBe(false)
  })
  it('stays inside a frame', () => {
    vi.stubGlobal('window', { self: {}, top: {} })
    expect(goStraight(leave)).toBe(false)
  })
  it('stays when nothing can be remembered', () => {
    vi.stubGlobal('sessionStorage', { getItem: () => { throw new Error('blocked') } })
    expect(goStraight(leave)).toBe(false)
    expect(leave).not.toHaveBeenCalled()
  })
})

describe('the page that was asked for', () => {
  it('is given back once, and is never the sign-in page itself', () => {
    open('/onboarding?signin=manual&invite=ABCDE-FGHJK#x')
    open('/login?error=failed')
    open('/callback?code=1&state=2')
    expect(wantedPage()).toBe('/onboarding?invite=ABCDE-FGHJK#x')
    expect(wantedPage()).toBeNull()
  })
  it('is forgotten when somebody signs out', () => {
    rememberPage()
    signedOut()
    expect(wantedPage()).toBeNull()
  })
  it.each(['https://evil.example', '//evil.example', '/\\evil.example', ''])('never leads out of Nesto: %s', (page) => {
    sessionStorage.setItem('sign-in.wanted', page)
    expect(wantedPage()).toBeNull()
  })
})
