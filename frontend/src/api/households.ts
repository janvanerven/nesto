import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'

export interface Household {
  id: string
  name: string
  created_at: string
  created_by: string
  /** IANA zone the household lives in; reminders and digests follow it. "UTC" means never set. */
  timezone: string
  /** ISO 4217 code shared expenses are shown in. */
  currency: string
  /** The signed-in user's role in this household. */
  role: 'owner' | 'member'
}

/** The time zone this device is in, e.g. "Europe/Amsterdam". */
export function deviceTimezone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined
  } catch {
    return undefined
  }
}

export interface Invite {
  code: string
  expires_at: string
  created_at: string | null
  created_by: string | null
}
export type InviteResponse = Invite

const PENDING_INVITE_KEY = 'nesto-invite'

/** Link that takes someone through sign-in and straight into the household. */
export function inviteLink(code: string): string {
  return `${window.location.origin}/onboarding?invite=${encodeURIComponent(code)}`
}

/**
 * An invite link is opened before signing in, and signing in leaves the app and
 * comes back without the query string. Park the code for this tab until then.
 */
export function capturePendingInvite(): void {
  try {
    const code = new URLSearchParams(window.location.search).get('invite')
    if (code) sessionStorage.setItem(PENDING_INVITE_KEY, code.slice(0, 100))
  } catch {
    // storage blocked: the code can still be typed in
  }
}

export function pendingInvite(): string {
  try {
    return sessionStorage.getItem(PENDING_INVITE_KEY) ?? ''
  } catch {
    return ''
  }
}

export function clearPendingInvite(): void {
  try {
    sessionStorage.removeItem(PENDING_INVITE_KEY)
  } catch {
    // nothing to clear
  }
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

export function useInvites(householdId: string) {
  return useQuery({
    queryKey: ['households', householdId, 'invites'],
    queryFn: () => apiFetch<Invite[]>(`/households/${householdId}/invites`),
    enabled: !!householdId && hasToken(),
  })
}

export function useCreateInvite(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<Invite>(`/households/${householdId}/invite`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['households', householdId, 'invites'] }),
  })
}

export function useRevokeInvite(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (code: string) =>
      apiFetch<void>(`/households/${householdId}/invites/${encodeURIComponent(code)}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['households', householdId, 'invites'] }),
  })
}

export function useRemoveMember(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (userId: string) =>
      apiFetch<void>(`/households/${householdId}/members/${encodeURIComponent(userId)}`, { method: 'DELETE' }),
    // Their assignments, invites and calendars changed too
    onSuccess: () => qc.invalidateQueries(),
  })
}

export function useTransferOwnership(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (userId: string) =>
      apiFetch<void>(`/households/${householdId}/owner`, {
        method: 'POST',
        body: JSON.stringify({ user_id: userId }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['households'] }),
  })
}

export function useLeaveHousehold(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<void>(`/households/${householdId}/leave`, { method: 'POST' }),
    onSuccess: () => {
      // Drop everything cached from the household that was just left
      qc.clear()
      window.location.assign('/onboarding')
    },
  })
}

export interface HouseholdMember {
  id: string
  display_name: string
  first_name: string | null
  avatar_url: string | null
  role: 'owner' | 'member'
  joined_at: string | null
}

export function useUpdateHousehold(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (update: { name?: string; timezone?: string; currency?: string }) =>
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
