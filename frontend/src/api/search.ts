import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'

export interface SearchHit {
  kind: 'reminder' | 'event' | 'list' | 'item' | 'person' | 'address' | 'card' | 'note'
  id: string
  title: string
  subtitle: string
  url: string
}

export function useSearch(householdId: string, q: string) {
  const term = q.trim()
  return useQuery({
    queryKey: ['search', householdId, term],
    queryFn: () => apiFetch<SearchHit[]>(`/households/${householdId}/search?q=${encodeURIComponent(term)}`),
    enabled: !!householdId && term.length >= 2 && hasToken(),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
    gcTime: 60_000,
  })
}
