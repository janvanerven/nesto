import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'

export interface Household {
  id: string
  name: string
  created_at: string
  created_by: string
  /** IANA zone the household lives in; reminders and digests follow it. "UTC" means never set. */
  timezone: string
}

/** The time zone this device is in, e.g. "Europe/Amsterdam". */
export function deviceTimezone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined
  } catch {
    return undefined
  }
}

export interface InviteResponse {
  code: string
  expires_at: string
}

export function useHouseholds() {
  return useQuery({
    queryKey: ['households'],
    queryFn: () => apiFetch<Household[]>('/households'),
    enabled: hasToken(),
  })
}

export function useCreateHousehold() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (name: string) =>
      apiFetch<Household>('/households', {
        method: 'POST',
        body: JSON.stringify({ name, timezone: deviceTimezone() }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['households'] }),
  })
}

export function useJoinHousehold() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (code: string) =>
      apiFetch<Household>('/households/join', {
        method: 'POST',
        body: JSON.stringify({ code }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['households'] }),
  })
}

export function useCreateInvite(householdId: string) {
  return useMutation({
    mutationFn: () => apiFetch<InviteResponse>(`/households/${householdId}/invite`, { method: 'POST' }),
  })
}

export interface HouseholdMember {
  id: string
  display_name: string
  first_name: string | null
  avatar_url: string | null
}

export function useUpdateHousehold(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (update: { name?: string; timezone?: string }) =>
      apiFetch<Household>(`/households/${householdId}`, {
        method: 'PATCH',
        body: JSON.stringify(update),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['households'] }),
  })
}

export function useHouseholdMembers(householdId: string) {
  return useQuery({
    queryKey: ['households', householdId, 'members'],
    queryFn: () => apiFetch<HouseholdMember[]>(`/households/${householdId}/members`),
    enabled: !!householdId && hasToken(),
  })
}
