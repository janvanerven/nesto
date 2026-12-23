import { create } from 'zustand'

export interface Toast {
  id: number
  message: string
  kind: 'error' | 'info'
}

interface ToastState {
  toasts: Toast[]
  show: (message: string, kind?: Toast['kind']) => void
  dismiss: (id: number) => void
}

let nextId = 1
const DURATION_MS = 5000

export const useToastStore = create<ToastState>((set, get) => ({
  toasts: [],
  show: (message, kind = 'error') => {
    // Collapse repeats (e.g. several queued mutations failing the same way)
    if (get().toasts.some((t) => t.message === message)) return
    const id = nextId++
    set((s) => ({ toasts: [...s.toasts.slice(-2), { id, message, kind }] }))
    setTimeout(() => get().dismiss(id), DURATION_MS)
  },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}))

export function showError(message: string) {
  useToastStore.getState().show(message, 'error')
}
