import { useQuery } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'
import { currentUserId, defineOffline, newId, patchCached, useOfflineMutation } from '@/offline/define'

export interface Notice {
  id: string
  household_id: string
  author_id: string
  content: string
  pinned: boolean
  created_at: string
  updated_at: string | null
}

export interface NoticeCreate {
  id?: string
  content: string
}

export interface NoticePatch {
  content?: string
  pinned?: boolean
}

export function useNotices(householdId: string, params?: { limit?: number; offset?: number }) {
  const query = new URLSearchParams()
  if (params?.limit) query.set('limit', String(params.limit))
  if (params?.offset) query.set('offset', String(params.offset))
  const qs = query.toString() ? `?${query}` : ''

  return useQuery({
    queryKey: ['notices', householdId, params],
    queryFn: () => apiFetch<Notice[]>(`/households/${householdId}/notices${qs}`),
    enabled: !!householdId && hasToken(),
  })
}

const createNotice = defineOffline<{ householdId: string; notice: NoticeCreate & { id: string } }, Notice>({
  name: 'notice.create',
  request: ({ householdId, notice }) => ({ method: 'POST', path: `/households/${householdId}/notices`, body: notice }),
  provisional: (qc, { householdId, notice }) => ({
    id: notice.id,
    household_id: householdId,
    author_id: currentUserId(qc),
    content: notice.content,
    pinned: false,
    created_at: new Date().toISOString(),
    updated_at: null,
  }),
  apply: (qc, v) => {
    const notice = createNotice.provisional!(qc, v)
    patchCached<Notice>(qc, ['notices', v.householdId], (rows, key) => {
      const offset = (key[2] as { offset?: number } | undefined)?.offset
      if (offset || rows.some((n) => n.id === notice.id)) return rows
      // Pinned notes stay on top, newest first below them
      const pinned = rows.filter((n) => n.pinned)
      return [...pinned, notice, ...rows.filter((n) => !n.pinned)]
    })
  },
  touches: ({ householdId }) => [['notices', householdId]],
})

const patchNotice = defineOffline<{ householdId: string; noticeId: string; patch: NoticePatch }, Notice>({
  name: 'notice.update',
  request: ({ householdId, noticeId, patch }) => ({
    method: 'PATCH', path: `/households/${householdId}/notices/${noticeId}`, body: patch,
  }),
  apply: (qc, { householdId, noticeId, patch }) =>
    patchCached<Notice>(qc, ['notices', householdId], (rows) =>
      rows.map((n) => (n.id === noticeId ? { ...n, ...patch } : n)),
    ),
  touches: ({ householdId }) => [['notices', householdId]],
})

const deleteNotice = defineOffline<{ householdId: string; noticeId: string }, void>({
  name: 'notice.delete',
  request: ({ householdId, noticeId }) => ({ method: 'DELETE', path: `/households/${householdId}/notices/${noticeId}` }),
  apply: (qc, { householdId, noticeId }) =>
    patchCached<Notice>(qc, ['notices', householdId], (rows) => rows.filter((n) => n.id !== noticeId)),
  touches: ({ householdId }) => [['notices', householdId]],
})

export function useCreateNotice(householdId: string) {
  return useOfflineMutation(createNotice, (notice: NoticeCreate) => ({
    householdId,
    notice: { ...notice, id: notice.id ?? newId() },
  }))
}

export function usePatchNotice(householdId: string) {
  return useOfflineMutation(patchNotice, ({ noticeId, ...patch }: NoticePatch & { noticeId: string }) => ({
    householdId, noticeId, patch,
  }))
}

export function useDeleteNotice(householdId: string) {
  return useOfflineMutation(deleteNotice, (noticeId: string) => ({ householdId, noticeId }))
}
