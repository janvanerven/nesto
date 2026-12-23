import { create } from 'zustand'

type ThemeMode = 'system' | 'light' | 'dark'

interface ThemeStore {
  mode: ThemeMode
  /** What is on screen now, with "system" resolved. */
  resolved: 'light' | 'dark'
  setMode: (mode: ThemeMode) => void
}

function getInitialMode(): ThemeMode {
  return (localStorage.getItem('nesto-theme') as ThemeMode) || 'system'
}

function applyTheme(mode: ThemeMode): 'light' | 'dark' {
  const isDark =
    mode === 'dark' || (mode === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', isDark)
  localStorage.setItem('nesto-theme', mode)
  return isDark ? 'dark' : 'light'
}

export const useThemeStore = create<ThemeStore>((set) => {
  const initial = getInitialMode()
  const resolved = applyTheme(initial)

  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    const current = (localStorage.getItem('nesto-theme') as ThemeMode) || 'system'
    if (current === 'system') set({ resolved: applyTheme('system') })
  })

  return {
    mode: initial,
    resolved,
    setMode: (mode) => {
      set({ mode, resolved: applyTheme(mode) })
    },
  }
})
