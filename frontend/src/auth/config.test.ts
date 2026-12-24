import { afterEach, describe, expect, it, vi } from 'vitest'

async function originFor(address?: string) {
  vi.resetModules()
  vi.stubGlobal('window', {
    __NESTO_CONFIG__: address === undefined ? undefined : { CELESTE_URL: address },
    localStorage: {},
    location: { origin: 'https://nesto.example.com' },
  })
  return (await import('./config')).celesteOrigin
}

afterEach(() => vi.unstubAllGlobals())

describe('celesteOrigin', () => {
  it.each([
    ['https://celeste.example.com', 'https://celeste.example.com'],
    ['https://celeste.example.com/', 'https://celeste.example.com'],
    ['https://Celeste.example.com:8443', 'https://celeste.example.com:8443'],
    ['http://localhost:8080', 'http://localhost:8080'],
    ['http://127.0.0.1', 'http://127.0.0.1'],
  ])('%s -> %s', async (address, origin) => expect(await originFor(address)).toBe(origin))

  it.each([
    undefined,
    '',
    'celeste.example.com',
    'http://celeste.example.com',
    'http://localhost.example.com',
    'https://celeste.example.com/embed',
    'https://celeste.example.com?a=1',
    'https://me:secret@celeste.example.com',
    'https://*.example.com',
    'https://celeste.example.com; script-src *',
    "https://celeste.example.com' 'self",
    'https://celeste.example.com https://other.example.com',
    'https://celeste.example.com\n',
    'https://celeste.example.com:99999',
    'javascript:alert(1)',
  ])('refuses %j', async (address) => expect(await originFor(address)).toBe(''))
})

describe('avizoOrigin', () => {
  async function avizoFor(address: string) {
    vi.resetModules()
    vi.stubGlobal('window', {
      __NESTO_CONFIG__: { AVIZO_URL: address },
      localStorage: {},
      location: { origin: 'https://nesto.example.com' },
    })
    return (await import('./config')).avizoOrigin
  }

  it('takes an https origin', async () => expect(await avizoFor('https://avizo.example.com/')).toBe('https://avizo.example.com'))
  it.each(['', 'http://avizo.example.com', 'https://avizo.example.com/widget', "https://avizo.example.com' *"])(
    'refuses %j',
    async (address) => expect(await avizoFor(address)).toBe(''),
  )
})
