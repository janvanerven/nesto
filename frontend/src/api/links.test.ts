import { describe, expect, it } from 'vitest'
import { frameOriginOf } from './links'

describe('frameOriginOf', () => {
  it.each([
    ['https://celeste.example.com', 'https://celeste.example.com'],
    ['https://celeste.example.com/', 'https://celeste.example.com'],
    ['https://Celeste.example.com:8443', 'https://celeste.example.com:8443'],
    ['http://localhost:8080', 'http://localhost:8080'],
    ['http://celeste.lan', 'http://celeste.lan'],
  ])('%s -> %s', (address, origin) => expect(frameOriginOf(address)).toBe(origin))

  it.each([
    undefined,
    '',
    'celeste.example.com',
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
  ])('refuses %j', (address) => expect(frameOriginOf(address)).toBe(''))
})
