/// <reference lib="webworker" />
import {
  cleanupOutdatedCaches,
  createHandlerBoundToURL,
  getCacheKeyForURL,
  precacheAndRoute,
  PrecacheController,
} from 'workbox-precaching'
import { NavigationRoute, registerRoute } from 'workbox-routing'
import { NetworkFirst } from 'workbox-strategies'

declare const self: ServiceWorkerGlobalScope

// Before the routes: a route that answers a request ends the event for later listeners
self.addEventListener('fetch', (event) => {
  if (event.request.mode === 'navigate') event.waitUntil(refreshPageHeaders().catch(() => undefined))
})

cleanupOutdatedCaches()
precacheAndRoute(self.__WB_MANIFEST)

// Opening or reloading any page offline serves the app itself; the app then
// shows the data it saved on this device. The API is never cached here.
registerRoute(
  new NavigationRoute(createHandlerBoundToURL('/index.html'), {
    denylist: [/^\/api\//, /^\/config\.js$/],
  }),
)

/**
 * The saved page keeps the headers it was saved with, the Content-Security-Policy
 * among them, until a release changes index.html. A setting that changes the
 * policy (the address of Céleste or Avizo, in Settings) would not reach a device before that. So after each page
 * load, look whether the server now sends another policy with the very same page,
 * and if so save that one for the next load.
 */
async function refreshPageHeaders() {
  const key = getCacheKeyForURL('/index.html')
  if (!key) return
  const cache = await caches.open(new PrecacheController().strategy.cacheName)
  const [saved, fresh] = await Promise.all([cache.match(key), fetch('/index.html', { cache: 'no-cache' })])
  if (!saved || !fresh.ok || fresh.redirected) return
  const policy = 'content-security-policy'
  if (fresh.headers.get(policy) === saved.headers.get(policy)) return
  const [savedText, freshText] = await Promise.all([saved.text(), fresh.clone().text()])
  if (savedText === freshText) await cache.put(key, fresh)
}

// Settings asks for this right after an address changed, so one reload is enough
self.addEventListener('message', (event) => {
  if ((event.data as { type?: string } | null)?.type !== 'refresh-page-headers') return
  event.waitUntil(
    refreshPageHeaders()
      .catch(() => undefined)
      .then(() => event.ports[0]?.postMessage('done')),
  )
})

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
