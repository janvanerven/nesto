import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider, createRouter } from '@tanstack/react-router'
import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client'
import { AuthProvider } from '@/auth/provider'
import { loadSignIn } from '@/auth/config'
import { opened } from '@/auth/straight'
import { capturePendingInvite } from '@/api/households'
import { onCacheRestored, persistOptions, queryClient } from '@/offline/query-client'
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
opened()

const router = createRouter({ routeTree })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}

// How people sign in is asked of the server first: the sign-in page and every
// request depend on it. A device that has been here before does not wait.
void loadSignIn().then(() => createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <PersistQueryClientProvider client={queryClient} persistOptions={persistOptions} onSuccess={onCacheRestored}>
      <AuthProvider>
        <RouterProvider router={router} />
      </AuthProvider>
    </PersistQueryClientProvider>
  </StrictMode>,
))
