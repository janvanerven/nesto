import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'

export interface Birthday {
  id: string
  household_id: string
  person_name: string
  birth_month: number
  birth_day: number
  birth_year: number | null
  /** Current age, or the age reached by someone who has passed away. */
  age: number | null
  /** YYYY-MM-DD the person passed away; their days become days of remembrance. */
  deceased_on: string | null
  created_by: string
  created_at: string
  updated_at: string
}

export interface BirthdayCreate {
  person_name: string
  birth_month: number
  birth_day: number
  birth_year?: number | null
  deceased_on?: string | null
}

export interface BirthdayUpdate {
  person_name?: string
  birth_month?: number
  birth_day?: number
  birth_year?: number | null
  deceased_on?: string | null
}

export function useBirthdays(householdId: string) {
  return useQuery({
    queryKey: ['birthdays', householdId],
    queryFn: () => apiFetch<Birthday[]>(`/households/${householdId}/birthdays`),
    enabled: !!householdId && hasToken(),
  })
}

export function useCreateBirthday(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (birthday: BirthdayCreate) =>
      apiFetch<Birthday>(`/households/${householdId}/birthdays`, {
        method: 'POST',
        body: JSON.stringify(birthday),
      }),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['birthdays', householdId] }),
        qc.invalidateQueries({ queryKey: ['contacts', householdId] }),
      ])
    },
  })
}

export function useUpdateBirthday(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ birthdayId, ...update }: BirthdayUpdate & { birthdayId: string }) =>
      apiFetch<Birthday>(`/households/${householdId}/birthdays/${birthdayId}`, {
        method: 'PATCH',
        body: JSON.stringify(update),
      }),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['birthdays', householdId] }),
        qc.invalidateQueries({ queryKey: ['contacts', householdId] }),
      ])
    },
  })
}

export function useDeleteBirthday(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (birthdayId: string) =>
      apiFetch<void>(`/households/${householdId}/birthdays/${birthdayId}`, { method: 'DELETE' }),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['birthdays', householdId] }),
        qc.invalidateQueries({ queryKey: ['contacts', householdId] }),
      ])
    },
  })
}
