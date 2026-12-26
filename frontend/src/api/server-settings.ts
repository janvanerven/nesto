import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, apiFetch, errorMessage, hasToken } from './client'
import { endSetupSession, inSetup, setupToken } from '@/auth/setup-session'

/**
 * The settings of Nesto as a whole, for the person who set it up. A saved
 * secret never comes back: `key_set` and `password_set` only say there is one.
 * `from_env` means the server's environment gives the value, so it is shown
 * but can't be changed here.
 */
export interface ServerSettings {
  sign_in: { issuer: string; client_id: string; public_url: string; from_env: boolean }
  avizo: { url: string; key_set: boolean; from_env: boolean; nesto_url: string; systems: string[] }
  /** Access tokens: the provider they come from and the groups that may read and change. `on`: one gets in. */
  tokens: { issuer: string; client_id: string; read_groups: string[]; write_groups: string[]; on: boolean }
  celeste: { url: string; from_env: boolean }
  sekura: { url: string; from_env: boolean }
  email: {
    host: string
    port: number
    user: string
    password_set: boolean
    sender: string
    use_tls: boolean
    from_env: boolean
  }
  digests: { daily_hour: number; weekly_hour: number; from_env: boolean }
  calendar: { allowed_hosts: string; from_env: boolean }
}

export type EmailChange = {
  host: string
  port: number
  user: string
  password: string
  remove_password: boolean
  sender: string
  use_tls: boolean
}

/**
 * Ask the settings routes. As the person signed in, or, on the set-up page, as
 * the set-up session the backup code gave. That session ends by itself (after
 * two hours, or when Nesto restarts): then it is back to the sign-in page.
 */
async function settingsFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  if (!inSetup()) return apiFetch<T>(path, options)
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${setupToken()}` },
  })
  if (response.status === 401) {
    endSetupSession()
    window.location.assign('/login')
    throw new ApiError(401, 'The set-up session is over. Sign in again.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new ApiError(response.status, errorMessage(response.status, body?.detail))
  }
  return response.json()
}

const key = () => ['server-settings', inSetup() ? 'setup' : 'person']

export function useServerSettings(enabled: boolean) {
  return useQuery({
    queryKey: key(),
    queryFn: () => settingsFetch<ServerSettings>('/settings'),
    enabled: enabled && (inSetup() || hasToken()),
  })
}

/** Every change answers with the settings as they now are; what depends on them is asked again. */
function useChange<Input>(request: (input: Input) => Promise<ServerSettings>) {
  const qc = useQueryClient()
  return useMutation({
    meta: { silentError: true },
    mutationFn: request,
    onSuccess: (settings) => {
      qc.setQueryData(key(), settings)
      for (const key of ['integrations', 'links', 'sekura']) void qc.invalidateQueries({ queryKey: [key] })
    },
  })
}

const put = (path: string) => (body: unknown) =>
  settingsFetch<ServerSettings>(`/settings/${path}`, { method: 'PUT', body: JSON.stringify(body) })

export const useConnectAvizo = () => useChange<{ url: string; key: string }>(put('avizo'))
export const useDisconnectAvizo = () =>
  useChange<void>(() => settingsFetch<ServerSettings>('/settings/avizo', { method: 'DELETE' }))
export const useSaveSignIn = () => useChange<{ issuer: string; client_id: string; public_url: string }>(put('sign-in'))
export const useRemoveSignIn = () =>
  useChange<void>(() => settingsFetch<ServerSettings>('/settings/sign-in', { method: 'DELETE' }))
export const useSaveAvizoSystems = () => useChange<{ systems: string }>(put('avizo/systems'))
export const useSaveTokens = () =>
  useChange<{ issuer: string; client_id: string; read_groups: string; write_groups: string }>(put('tokens'))
export const useRemoveTokens = () =>
  useChange<void>(() => settingsFetch<ServerSettings>('/settings/tokens', { method: 'DELETE' }))
export const useSaveCeleste = () => useChange<{ url: string }>(put('celeste'))
export const useSaveSekuraAddress = () => useChange<{ url: string }>(put('sekura'))
export const useSaveEmail = () => useChange<EmailChange>(put('email'))
export const useSaveDigestHours = () => useChange<{ daily_hour: number; weekly_hour: number }>(put('digests'))
export const useSaveCalendarHosts = () => useChange<{ allowed_hosts: string }>(put('calendar'))

export function useTestAvizo() {
  return useMutation({
    meta: { silentError: true },
    mutationFn: () => settingsFetch<{ ok: boolean }>('/settings/avizo/test', { method: 'POST' }),
  })
}

/**
 * Open the app again so a changed address of Céleste or Avizo can be shown in
 * its frame: the page's security policy names them and is set when the page
 * loads. An installed app keeps the page it saved, so it is first asked to
 * fetch the new policy.
 */
export async function reloadForNewAddresses(): Promise<void> {
  const worker = 'serviceWorker' in navigator ? navigator.serviceWorker.controller : null
  if (worker) {
    await new Promise<void>((resolve) => {
      const channel = new MessageChannel()
      channel.port1.onmessage = () => resolve()
      setTimeout(resolve, 3000)
      worker.postMessage({ type: 'refresh-page-headers' }, [channel.port2])
    })
  }
  window.location.reload()
}

// --- Kluzo, the household's authorisation service ------------------------------

export interface KluzoStatus {
  url: string
  mode: 'off' | 'shadow'
  state:
    | 'not_connected' | 'asking' | 'requested' | 'rejected' | 'connected' | 'manifest_pending'
    | 'app_disabled' | 'invalid_client' | 'sign_in_changed'
  problem: string
  /** Of the waiting request: Kluzo shows the same one. */
  fingerprint: string | null
  widened: string[]
  can_connect: boolean
  enrolled_before: boolean
  told_at: string | null
  tell_problem: string
  could_not_ask: number
  fresh_login: number
  dropped: number
  mismatches: {
    total: number
    /** How many of them are about your own household or Nesto as a whole. */
    own_total: number
    items: {
      user_id: string
      permission: string
      resource: string
      route: string
      reason: string
      count: number
      last_at: string
    }[]
    /** Other households: numbers only, nothing that says who or which. */
    others: { permission: string; route: string; count: number }[]
  }
}

// Under 'server-settings', so it is never saved on the device
const kluzoKey = ['server-settings', 'kluzo']

export function useKluzo() {
  return useQuery({
    queryKey: kluzoKey,
    queryFn: () => settingsFetch<KluzoStatus>('/settings/kluzo'),
    enabled: hasToken(),
    // While a request waits, the answer changes by itself
    refetchInterval: (query) =>
      query.state.data?.state === 'asking' || query.state.data?.state === 'requested' ? 5000 : false,
  })
}

function useKluzoChange<Input>(method: string, path: string) {
  const qc = useQueryClient()
  return useMutation({
    meta: { silentError: true },
    mutationFn: (input: Input) =>
      settingsFetch<KluzoStatus>(`/settings/kluzo/${path}`, {
        method,
        body: input === undefined ? undefined : JSON.stringify(input),
      }),
    onSuccess: (status) => qc.setQueryData(kluzoKey, status),
  })
}

export const useConnectKluzo = () => useKluzoChange<{ url: string; again: boolean }>('PUT', 'connection')
export const useDisconnectKluzo = () => useKluzoChange<void>('DELETE', 'connection')
export const useSaveKluzoMode = () => useKluzoChange<{ mode: 'off' | 'shadow' }>('PUT', 'mode')
export const useTellKluzo = () => useKluzoChange<void>('POST', 'tell')
export const useClearKluzoMismatches = () => useKluzoChange<void>('DELETE', 'mismatches')
