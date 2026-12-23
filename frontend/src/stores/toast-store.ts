import { create } from 'zustand'

export interface Toast {
  id: number
  message: string
  kind: 'error' | 'info'
  /** Optional button, e.g. Undo. Tapping it runs the action and closes the toast. */
  action?: { label: string; run: () => void }
}

interface ToastState {
  toasts: Toast[]
  show: (message: string, kind?: Toast['kind'], action?: Toast['action']) => void
  dismiss: (id: number) => void
}

let nextId = 1
const DURATION_MS = 5000

export const useToastStore = create<ToastState>((set, get) => ({
  toasts: [],
  show: (message, kind = 'error', action) => {
    // Collapse repeats (e.g. several queued mutations failing the same way)
    if (get().toasts.some((t) => t.message === message)) return
    const id = nextId++
    set((s) => ({ toasts: [...s.toasts.slice(-2), { id, message, kind, action }] }))
    setTimeout(() => get().dismiss(id), DURATION_MS)
  },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}))

export function showError(message: string) {
  useToastStore.getState().show(message, 'error')
}
