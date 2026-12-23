import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'

export interface InboxItem {
  id: string
  title: string
  body: string
  url: string
  created_at: string
  read_at: string | null
}

export interface Inbox {
  unread: number
  items: InboxItem[]
}

/** Everything Nesto told you, whether or not a push notification reached this device. */
export function useInbox() {
  return useQuery({
    queryKey: ['inbox'],
    queryFn: () => apiFetch<Inbox>('/auth/me/notifications'),
    enabled: hasToken(),
    refetchInterval: 5 * 60 * 1000,
  })
}

export function useMarkInboxRead() {
  const qc = useQueryClient()
  return useMutation({
    meta: { silentError: true },
    mutationFn: (ids?: string[]) =>
      apiFetch<void>('/auth/me/notifications/read', { method: 'POST', body: JSON.stringify(ids ? { ids } : {}) }),
    onMutate: (ids) => {
      const now = new Date().toISOString()
      qc.setQueryData<Inbox>(['inbox'], (old) => {
        if (!old) return old
        const items = old.items.map((i) => (!i.read_at && (!ids || ids.includes(i.id)) ? { ...i, read_at: now } : i))
        return { unread: items.filter((i) => !i.read_at).length, items }
      })
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['inbox'] }),
  })
}
