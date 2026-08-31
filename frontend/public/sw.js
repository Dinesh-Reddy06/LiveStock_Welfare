/**
 * Hand-rolled service worker — app-shell caching only, no new dependency
 * (no Workbox/vite-plugin-pwa; matches the project's stated preference for
 * avoiding extra libraries where a small local implementation does the
 * job, same reasoning as Icon.tsx's inline SVGs).
 *
 * Scope, deliberately narrow:
 *   - Caches this app's own static assets (the page shell, JS/CSS bundles,
 *     icons) so the app can be OPENED while offline.
 *   - Never caches API responses. Every request to the backend (a
 *     different origin from the frontend — see VITE_API_BASE_URL) is
 *     passed straight through to the network, uncached. This service
 *     worker makes no claim about live data working offline; that's
 *     handled at the application level for the one workflow the brief
 *     calls out (queuing a health report while offline — see
 *     ReportHealthIssue.tsx's offline queue), not by silently serving
 *     stale API data from a cache.
 *   - Never fabricates a response for a request it can't fulfill — a
 *     truly uncached, unreachable request fails exactly as it would with
 *     no service worker at all.
 */

const CACHE_VERSION = 'app-shell-v1'

self.addEventListener('install', () => {
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const names = await caches.keys()
      await Promise.all(names.filter((name) => name !== CACHE_VERSION).map((name) => caches.delete(name)))
      await self.clients.claim()
    })(),
  )
})

function isOwnOrigin(url) {
  return url.origin === self.location.origin
}

// Only static, cacheable asset requests — not the API, not POST/PUT
// requests, not anything cross-origin.
function isCacheableAsset(request, url) {
  if (request.method !== 'GET') return false
  if (!isOwnOrigin(url)) return false
  return (
    request.mode === 'navigate' ||
    ['script', 'style', 'image', 'font', 'manifest'].includes(request.destination)
  )
}

self.addEventListener('fetch', (event) => {
  const { request } = event
  const url = new URL(request.url)

  if (!isCacheableAsset(request, url)) {
    // Cross-origin (the API), a mutating request, or anything else this
    // service worker doesn't recognize — always go straight to the
    // network, untouched.
    return
  }

  if (request.mode === 'navigate') {
    // App-shell navigation: try the network first (so a signed-in user
    // always sees the current build when online), falling back to the
    // last cached shell when offline.
    event.respondWith(
      (async () => {
        try {
          const response = await fetch(request)
          const cache = await caches.open(CACHE_VERSION)
          cache.put(request, response.clone())
          return response
        } catch {
          const cache = await caches.open(CACHE_VERSION)
          const cached = await cache.match(request)
          return cached ?? cache.match('/index.html') ?? Response.error()
        }
      })(),
    )
    return
  }

  // Static assets (JS/CSS/images/fonts): cache-first, refreshed in the
  // background on every successful fetch (stale-while-revalidate) — fast
  // repeat loads, and the cache stays current whenever the network is up.
  event.respondWith(
    (async () => {
      const cache = await caches.open(CACHE_VERSION)
      const cached = await cache.match(request)
      const networkFetch = fetch(request)
        .then((response) => {
          if (response.ok) cache.put(request, response.clone())
          return response
        })
        .catch(() => undefined)
      return cached ?? (await networkFetch) ?? Response.error()
    })(),
  )
})
