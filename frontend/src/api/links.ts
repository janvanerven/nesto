import { useQuery } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'

/**
 * What the app needs to know about the services around Nesto. They are set on
 * the Settings page and read here when the app opens, so nothing about them
 * is built into the app or written into the frontend container.
 */
export interface Links {
  celeste_url: string
  avizo_url: string
  vapid_public_key: string
}

/**
 * The origin of a usable address for a service shown in a frame (Céleste, Avizo),
 * or '' when it is not one: http or https and a plain host name, no path. The
 * server only saves such an address; this is the same check on what comes back.
 */
export function frameOriginOf(address: string | undefined): string {
  if (!address) return ''
  const label = '[a-z0-9]([a-z0-9-]*[a-z0-9])?'
  const allowed = new RegExp(String.raw`^https?://${label}(\.${label})*(:[1-9][0-9]{0,4})?/?$`, 'i')
  if (!allowed.test(address)) return ''
  try {
    return new URL(address).origin
  } catch {
    return ''
  }
}

/** Kept on the device (unlike 'integrations'), so Home looks the same offline. */
export function useLinks() {
  return useQuery({
    queryKey: ['links'],
    queryFn: () => apiFetch<Links>('/auth/me/links'),
    enabled: hasToken(),
    staleTime: 5 * 60 * 1000,
  })
}

/** Where the separate Céleste service runs. Empty: no assistant. */
export function useCelesteOrigin(): string {
  return frameOriginOf(useLinks().data?.celeste_url)
}

/** Where Avizo, the shared notification center, runs. Empty: the bell opens Nesto's own inbox. */
export function useAvizoOrigin(): string {
  return frameOriginOf(useLinks().data?.avizo_url)
}
