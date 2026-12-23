/// <reference lib="webworker" />
import { cleanupOutdatedCaches, createHandlerBoundToURL, precacheAndRoute } from 'workbox-precaching'
import { NavigationRoute, registerRoute } from 'workbox-routing'
import { NetworkFirst } from 'workbox-strategies'

declare const self: ServiceWorkerGlobalScope

cleanupOutdatedCaches()
precacheAndRoute(self.__WB_MANIFEST)

// Opening or reloading any page offline serves the app itself; the app then
// shows the data it saved on this device. The API is never cached here.
registerRoute(
  new NavigationRoute(createHandlerBoundToURL('/index.html'), {
    denylist: [/^\/api\//, /^\/config\.js$/],
  }),
)

// Sign-in settings written at container start: fresh when online, last known offline
registerRoute(
  ({ url }) => url.origin === self.location.origin && url.pathname === '/config.js',
  new NetworkFirst({
    cacheName: 'nesto-config',
    networkTimeoutSeconds: 3,
    plugins: [
      {
        // Only ever keep the real thing, never an error page
        cacheWillUpdate: async ({ response }) =>
          response.ok && (response.headers.get('content-type') ?? '').includes('javascript') ? response : null,
      },
    ],
  }),
)

// Take over as soon as a new version is installed instead of waiting for every
// tab and the installed app to be closed. The page reloads itself once when
// that happens (see main.tsx), so the UI and the API never drift apart.
self.addEventListener('install', () => {
  void self.skipWaiting()
})
self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim())
})

self.addEventListener('push', (event) => {
  if (!event.data) return

  let data: { title: string; body: string; url?: string }
  try {
    data = event.data.json()
  } catch {
    data = { title: 'Nesto', body: event.data.text() }
  }
  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      icon: '/icon-192.png',
      badge: '/icon-192.png',
      data: { url: data.url ?? '/' },
    })
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url: string = (event.notification.data as { url: string }).url
  event.waitUntil(
    self.clients
      .matchAll({ type: 'window', includeUncontrolled: true })
      .then(async (clients) => {
        // Reuse an open Nesto window and take it to the right page
        const existing = clients[0]
        if (!existing) return self.clients.openWindow(url)
        await existing.focus()
        if (new URL(existing.url).pathname !== url) await existing.navigate(url).catch(() => null)
      })
  )
})
