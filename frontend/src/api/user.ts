import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'

export interface User {
  id: string
  email: string
  display_name: string
  first_name: string | null
  avatar_url: string | null
  email_digest_daily: boolean
  email_digest_weekly: boolean
  reminders_tasks: boolean
  reminders_events: boolean
  created_at: string
  last_login: string
}

export function useCurrentUser() {
  return useQuery({
    queryKey: ['user', 'me'],
    queryFn: () => apiFetch<User>('/auth/me'),
    enabled: hasToken(),
  })
}

export function useUpdateUser() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (data: { first_name?: string; avatar_url?: string | null; email_digest_daily?: boolean; email_digest_weekly?: boolean; reminders_tasks?: boolean; reminders_events?: boolean }) =>
      apiFetch<User>('/auth/me', {
        method: 'PATCH',
        body: JSON.stringify(data),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['user', 'me'] }),
  })
}

export interface Integrations {
  /** SMTP is set up: email reminders and digests can be sent. */
  email: boolean
  /** Web Push keys are set up. */
  push: boolean
  /** A Sekura server is configured. */
  documents: boolean
  /** This person may change the settings of Nesto as a whole. */
  admin: boolean
  /** And also what decides who gets in. Not someone whom only Kluzo makes an administrator. */
  sets_access: boolean
}

export function useIntegrations() {
  return useQuery({
    queryKey: ['integrations'],
    queryFn: () => apiFetch<Integrations>('/auth/me/integrations'),
    enabled: hasToken(),
    staleTime: 5 * 60 * 1000,
  })
}
