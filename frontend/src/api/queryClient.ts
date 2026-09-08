import { QueryClient } from '@tanstack/react-query'

import { ApiError } from './apiClient'

/**
 * The app's single QueryClient, tuned for weak/intermittent field networks.
 *
 * Before this existed, every page was `useState(null)` + `useEffect(fetch)` +
 * a full-page "Loading…" gate, with no cache at all — so revisiting a page
 * refetched everything, two components needing the same data issued two
 * requests, and every mutation was followed by a full list refetch. On a
 * connection where one request already costs a few hundred milliseconds,
 * that is the whole "everything buffers" problem.
 *
 * The defaults below are the policy; individual hooks in ./hooks.ts only
 * override them where a resource genuinely differs.
 */

/** Data stays "fresh" this long — inside the window, navigating back to a
 *  page renders instantly from cache and issues no request at all. */
const DEFAULT_STALE_TIME_MS = 5 * 60_000

/** How long an unused entry survives in memory. Comfortably longer than
 *  staleTime so returning to a page still gets an instant paint (stale, then
 *  quietly revalidated) rather than a spinner. */
const DEFAULT_GC_TIME_MS = 30 * 60_000

/** A 4xx is the server's considered answer — retrying it just burns a
 *  scarce connection. Only genuine network/5xx failures are worth retrying. */
function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false
  return failureCount < 2
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: DEFAULT_STALE_TIME_MS,
      gcTime: DEFAULT_GC_TIME_MS,
      // THE tab-switch fix. Returning to the tab must never re-request
      // everything on screen; the cached data is still perfectly good.
      refetchOnWindowFocus: false,
      // Reconnecting after a dropout is a real reason to refresh, unlike
      // merely focusing the tab.
      refetchOnReconnect: true,
      // Respects staleTime: a remount inside the fresh window is a cache
      // read, not a request.
      refetchOnMount: true,
      retry: shouldRetry,
      retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 8000),
      // Attempt the request even when the browser reports itself offline —
      // navigator.onLine is unreliable on the connections this app targets,
      // and a cached value is shown regardless while it tries.
      networkMode: 'offlineFirst',
    },
    mutations: {
      // A write is not safe to replay blindly; surface the failure and let
      // the user decide.
      retry: false,
      networkMode: 'offlineFirst',
    },
  },
})
