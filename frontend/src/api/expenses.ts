import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch, getAccessToken, hasToken } from './client'

export interface Expense {
  id: string
  household_id: string
  kind: 'expense' | 'settlement'
  description: string
  amount_cents: number
  paid_by: string
  day: string
  created_by: string
  created_at: string
  shares: { user_id: string; share_cents: number }[]
}

export interface ExpenseInput {
  kind: 'expense' | 'settlement'
  description: string
  amount_cents: number
  paid_by: string
  day: string
  /** Split equally between these people. */
  split_between?: string[]
  /** Or exact shares that add up to the amount. */
  shares?: { user_id: string; share_cents: number }[]
  /** For a payback: who received it. */
  to_user?: string
}

export interface ExpenseOverview {
  currency: string
  balances: { user_id: string; balance_cents: number }[]
  settle: { from_user: string; to_user: string; amount_cents: number }[]
  expenses: Expense[]
}

export function useExpenses(householdId: string) {
  return useQuery({
    queryKey: ['expenses', householdId],
    queryFn: () => apiFetch<ExpenseOverview>(`/households/${householdId}/expenses`),
    enabled: !!householdId && hasToken(),
  })
}

export function useSaveExpense(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...expense }: ExpenseInput & { id?: string }) =>
      id
        ? apiFetch<Expense>(`/households/${householdId}/expenses/${id}`, { method: 'PUT', body: JSON.stringify(expense) })
        : apiFetch<Expense>(`/households/${householdId}/expenses`, {
            method: 'POST',
            // The id makes a repeated send harmless: money must never be recorded twice
            body: JSON.stringify({ ...expense, id: crypto.randomUUID() }),
          }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['expenses', householdId] }),
  })
}

export function useDeleteExpense(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => apiFetch<void>(`/households/${householdId}/expenses/${id}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['expenses', householdId] }),
  })
}

export async function downloadExpensesCsv(householdId: string): Promise<void> {
  const token = getAccessToken()
  const res = await fetch(`/api/households/${householdId}/expenses/export.csv`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (!res.ok) throw new Error('Could not export the expenses')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(await res.blob())
  a.download = 'nesto-expenses.csv'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
