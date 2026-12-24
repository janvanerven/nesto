import { create } from 'zustand'

interface CelesteState {
  open: boolean
  /** Opened at least once: from then on her frame stays, and with it the conversation. */
  opened: boolean
  /** What opened her, to give the focus back to. */
  opener: HTMLElement | null
  show: (opener?: HTMLElement | null) => void
  close: () => void
}

/** Céleste's sheet lives at the root of the app, so any page can open it. */
export const useCelesteStore = create<CelesteState>((set, get) => ({
  open: false,
  opened: false,
  opener: null,
  show: (opener = null) => set({ open: true, opened: true, opener }),
  close: () => {
    const { opener } = get()
    set({ open: false, opener: null })
    if (opener?.isConnected) opener.focus({ preventScroll: true })
  },
}))
