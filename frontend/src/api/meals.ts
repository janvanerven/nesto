import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'

export type MealSlot = 'breakfast' | 'lunch' | 'dinner'

export interface Meal {
  id: string
  household_id: string
  day: string
  slot: MealSlot
  title: string
  recipe_url: string | null
  notes: string
  created_by: string
  created_at: string
}

export interface MealInput {
  day: string
  slot: MealSlot
  title: string
  recipe_url: string | null
  notes: string
}

export function useMeals(householdId: string, start: string, end: string) {
  return useQuery({
    queryKey: ['meals', householdId, start, end],
    queryFn: () => apiFetch<Meal[]>(`/households/${householdId}/meals?start=${start}&end=${end}`),
    enabled: !!householdId && hasToken(),
    placeholderData: (previous) => previous,
  })
}

export function useSaveMeal(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    // With an id: change that meal. Without: plan a new one.
    mutationFn: ({ id, ...meal }: MealInput & { id?: string }) =>
      id
        ? apiFetch<Meal>(`/households/${householdId}/meals/${id}`, { method: 'PATCH', body: JSON.stringify(meal) })
        : apiFetch<Meal>(`/households/${householdId}/meals`, {
            method: 'POST',
            body: JSON.stringify({ ...meal, id: crypto.randomUUID() }),
          }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['meals', householdId] }),
  })
}

export function useDeleteMeal(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => apiFetch<void>(`/households/${householdId}/meals/${id}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['meals', householdId] }),
  })
}
