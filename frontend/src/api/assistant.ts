import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'

/** The household's OpenRouter key and model, used to read recipes. Conversations are Céleste's. */
export interface AiModelOption {
  id: string
  label: string
}

export interface AiSettings {
  has_key: boolean
  label: string
  model: string
  models: AiModelOption[]
}

export interface AiSettingsUpdate {
  api_key?: string
  model?: string
}

export interface AiKeyTestResult {
  ok: boolean
  label: string
}

export function useAiSettings(householdId: string) {
  return useQuery({
    queryKey: ['ai-settings', householdId],
    queryFn: () => apiFetch<AiSettings>(`/households/${householdId}/assistant/settings`),
    enabled: !!householdId && hasToken(),
  })
}

export function useSaveAiSettings(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    meta: { silentError: true },
    mutationFn: (update: AiSettingsUpdate) =>
      apiFetch<AiSettings>(`/households/${householdId}/assistant/settings`, {
        method: 'PUT',
        body: JSON.stringify(update),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['ai-settings', householdId] }),
  })
}

export function useDeleteAiSettings(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    meta: { silentError: true },
    mutationFn: () =>
      apiFetch<void>(`/households/${householdId}/assistant/settings`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['ai-settings', householdId] }),
  })
}

export function useTestAiSettings(householdId: string) {
  const qc = useQueryClient()
  return useMutation({
    meta: { silentError: true },
    mutationFn: () =>
      apiFetch<AiKeyTestResult>(`/households/${householdId}/assistant/settings/test`, {
        method: 'POST',
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['ai-settings', householdId] }),
  })
}
