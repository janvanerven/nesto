import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider, createRouter } from '@tanstack/react-router'
import { MutationCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from '@/auth/provider'
import { ApiError } from '@/api/client'
import { capturePendingInvite } from '@/api/households'
import { showError } from '@/stores/toast-store'
import { routeTree } from './routeTree.gen'
import '@/styles/index.css'

declare module '@tanstack/react-query' {
  interface Register {
    mutationMeta: {
      /** Set when the caller shows the failure itself (inline form error). */
      silentError?: boolean
    }
  }
}

const queryClient = new QueryClient({
  // Every failed write tells the user why, unless the caller opts out.
  mutationCache: new MutationCache({
    onError: (error, _vars, _ctx, mutation) => {
      if (mutation.meta?.silentError) return
      // 401s are handled by apiFetch (refresh, then redirect to login)
      if (error instanceof ApiError && error.status === 401) return
      if (window.location.pathname === '/onboarding') return
      const offline = typeof navigator !== 'undefined' && navigator.onLine === false
      showError(
        offline
          ? "You're offline. That change wasn't saved."
          : error.message || "Something went wrong. That change wasn't saved.",
      )
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60,
      // Don't retry on auth errors — our apiFetch handles refresh/redirect
      retry: (failureCount, error) => {
        // 4xx won't get better on a retry; only retry network/5xx once
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false
        return failureCount < 1
      },
    },
  },
})

// A new service worker takes control right after a deploy. Reload once so the
// page runs the new build (not on first install, when there was no controller).
if ('serviceWorker' in navigator && navigator.serviceWorker.controller) {
  let reloading = false
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (reloading) return
    reloading = true
    window.location.reload()
  })
}

capturePendingInvite()

const router = createRouter({ routeTree })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <RouterProvider router={router} />
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
)
