/**
 * Load the household's everyday data ahead of time, so it is on the device
 * before it is needed: the grocery list has to open in a shop with no signal
 * even if nobody looked at it at home first.
 *
 * The keys here must match the ones the pages use (see src/api/*). Anything
 * that drifts simply is not pre-loaded; it still loads normally when online.
 */
import { useEffect } from 'react'
import { onlineManager, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { apiFetch } from '@/api/client'
import type { ShoppingList } from '@/api/lists'
import { calendarWindow, formatDateISO, mondayOf } from '@/utils/dates'

const FRESH_FOR = 5 * 60 * 1000
const MAX_LISTS = 30

async function warm(qc: QueryClient, h: string) {
  const load = (queryKey: unknown[], path: string) =>
    qc.prefetchQuery({ queryKey, queryFn: () => apiFetch(path), staleTime: FRESH_FOR })
  const base = `/households/${h}`

  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const week = new Date(today)
  week.setDate(week.getDate() + 7)
  const [calStart, calEnd] = calendarWindow(mondayOf(today))
  const [homeStart, homeEnd] = [formatDateISO(today), formatDateISO(week)]

  await Promise.all([
    load(['tasks', h, undefined], `${base}/tasks`),
    load(['tasks', h, { status: 'pending' }], `${base}/tasks?status=pending`),
    load(['tasks', h, { status: 'done' }], `${base}/tasks?status=done`),
    load(['lists', h, undefined], `${base}/lists`),
    load(['lists', h, 'active'], `${base}/lists?status=active`),
    load(['notices', h, { limit: 20, offset: 0 }], `${base}/notices?limit=20`),
    load(['events', h, calStart, calEnd], `${base}/events?start=${calStart}&end=${calEnd}`),
    load(['events', h, homeStart, homeEnd], `${base}/events?start=${homeStart}&end=${homeEnd}`),
    load(['external-events', h, calStart, calEnd], `${base}/external-events?start=${calStart}&end=${calEnd}`),
    load(['households', h, 'members'], `${base}/members`),
    load(['contacts', h], `${base}/contacts`),
    load(['birthdays', h], `${base}/birthdays`),
    load(['cards', h], `${base}/cards`),
  ])

  // The lists themselves: what is on each active one
  const lists = qc.getQueryData<ShoppingList[]>(['lists', h, 'active']) ?? []
  await Promise.all(
    lists.slice(0, MAX_LISTS).map((l) => load(['list-items', h, l.id], `${base}/lists/${l.id}/items`)),
  )
}

export function useWarmCache(householdId: string | undefined) {
  const qc = useQueryClient()
  useEffect(() => {
    if (!householdId) return
    const run = () => {
      if (onlineManager.isOnline() && !document.hidden) void warm(qc, householdId).catch(() => {})
    }
    // After first paint, and again whenever the connection comes back
    const timer = setTimeout(run, 1500)
    const unsubscribe = onlineManager.subscribe((online) => {
      if (online) setTimeout(run, 3000)
    })
    return () => {
      clearTimeout(timer)
      unsubscribe()
    }
  }, [householdId, qc])
}
