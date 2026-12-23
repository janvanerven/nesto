import { QueryClient } from '@tanstack/react-query'
import { expect, it, vi } from 'vitest'
import { refreshHousehold } from './use-live-updates'

it('refreshes each kind of household data once', () => {
  const qc = new QueryClient()
  const invalidate = vi.spyOn(qc, 'invalidateQueries')
  refreshHousehold(qc)
  const keys = invalidate.mock.calls.map(([filters]) => String(filters?.queryKey?.[0]))
  expect(keys).toEqual(expect.arrayContaining(['tasks', 'events', 'lists', 'list-items', 'notices', 'contacts', 'birthdays']))
  expect(new Set(keys).size).toBe(keys.length)
})
