import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createCelesteLink, READY_TIMEOUT_MS } from './celeste-link'

const origin = 'https://celeste.example.com'
const ready = { source: 'celeste', v: 1, type: 'ready', signedIn: true }
const changed = { source: 'celeste', v: 1, type: 'changed' }
const open = (mode: string) => [{ source: 'celeste', v: 1, type: 'open', mode }, origin]

function setup() {
  const frame = { postMessage: vi.fn() }
  const onStatus = vi.fn()
  const onChanged = vi.fn()
  const link = createCelesteLink({
    origin,
    frameWindow: () => frame as unknown as Window,
    mode: 'light',
    onStatus,
    onChanged,
  })
  const receive = (data: unknown, from: { source?: unknown; origin?: string } = {}) =>
    link.receive({ source: frame, origin, data, ...from } as MessageEvent)
  link.start()
  return { frame, onStatus, onChanged, link, receive }
}

beforeEach(() => void vi.useFakeTimers())
afterEach(() => void vi.useRealTimers())

describe('messages with Céleste', () => {
  it('ignores another origin and another window', () => {
    const { receive, frame, onChanged, onStatus } = setup()
    for (const from of [{ origin: 'https://other.example.com' }, { source: { postMessage: vi.fn() } }, { source: null }]) {
      receive(ready, from)
      receive(changed, from)
    }
    expect(frame.postMessage).not.toHaveBeenCalled()
    expect(onChanged).not.toHaveBeenCalled()
    expect(onStatus.mock.calls).toEqual([['loading']])
  })

  it.each([
    null, 'ready', 7, {}, { ...ready, v: 2 }, { ...ready, source: 'other' }, { ...ready, signedIn: 'yes' }, { ...ready, type: 'close' },
  ])('ignores %j', (data) => {
    const { receive, frame, onChanged, onStatus } = setup()
    receive(data)
    expect(frame.postMessage).not.toHaveBeenCalled()
    expect(onChanged).not.toHaveBeenCalled()
    expect(onStatus.mock.calls).toEqual([['loading']])
  })

  it('sends only the colour mode, after each ready and when it changes', () => {
    const { receive, frame, link } = setup()
    link.setMode('dark')
    expect(frame.postMessage).not.toHaveBeenCalled()
    receive(ready)
    expect(frame.postMessage.mock.calls).toEqual([open('dark')])
    receive({ ...ready, signedIn: false })
    expect(frame.postMessage.mock.calls).toEqual([open('dark'), open('dark')])
    link.setMode('light')
    link.setMode('light')
    expect(frame.postMessage.mock.calls).toEqual([open('dark'), open('dark'), open('light')])
  })

  it('waits for ready again after a new start', () => {
    const { receive, frame, link } = setup()
    receive(ready)
    link.start()
    link.setMode('dark')
    expect(frame.postMessage).toHaveBeenCalledTimes(1)
  })

  it('passes on that something changed', () => {
    const { receive, onChanged } = setup()
    receive(changed)
    expect(onChanged).toHaveBeenCalledTimes(1)
  })
})

describe('no answer', () => {
  it('gives up after 8 seconds, and recovers when she answers late', () => {
    const { receive, onStatus } = setup()
    expect(READY_TIMEOUT_MS).toBe(8000)
    vi.advanceTimersByTime(7999)
    expect(onStatus).toHaveBeenLastCalledWith('loading')
    vi.advanceTimersByTime(1)
    expect(onStatus).toHaveBeenLastCalledWith('unreachable')
    receive(ready)
    expect(onStatus).toHaveBeenLastCalledWith('ready')
  })

  it('stays ready when she answered in time', () => {
    const { receive, onStatus } = setup()
    receive(ready)
    vi.advanceTimersByTime(60_000)
    expect(onStatus).toHaveBeenLastCalledWith('ready')
  })

  it('stops waiting when the frame is gone', () => {
    const { link, onStatus } = setup()
    link.stop()
    vi.advanceTimersByTime(60_000)
    expect(onStatus.mock.calls).toEqual([['loading']])
  })
})
