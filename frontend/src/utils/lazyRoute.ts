import { lazy, type ComponentType, type LazyExoticComponent } from 'react'

/**
 * Route-level code splitting, with the one thing plain `React.lazy` is
 * missing: the ability to fetch a chunk BEFORE it is needed.
 *
 * Why splitting at all
 * --------------------
 * This app has five role experiences in one bundle. A farmer on a weak rural
 * connection was downloading the official analytics screens, the India risk
 * map and the admin verification queue before their own dashboard could
 * paint, and none of it was code they are even permitted to open. Splitting
 * by route means each role downloads roughly its own share.
 *
 * Why preloading matters more than splitting
 * ------------------------------------------
 * Naive splitting trades one problem for another: every navigation becomes a
 * network round trip, which on exactly the connections we care about shows
 * up as a stall between tapping a nav link and seeing the page. That would
 * be a straight regression against this project's first priority.
 *
 * So every route chunk here is preloadable, and Layout warms the current
 * role's chunks during idle time after the first screen has painted (see
 * useRoutePreloading). By the time a farmer taps "My Animals", that chunk is
 * usually already in memory and the navigation is synchronous — no spinner,
 * no fallback, nothing.
 *
 * `preload()` is idempotent: a SUCCESSFUL promise is kept, so warming a chunk
 * that is already loading or loaded costs nothing and issues no second
 * request. A FAILED one is deliberately not kept — see below.
 */
export type PreloadableComponent<P extends object> = LazyExoticComponent<ComponentType<P>> & {
  /** Start fetching this route's chunk now. Safe to call repeatedly. */
  preload: () => Promise<unknown>
}

/** Attempts, and how long to wait between them, when a chunk fails to load. */
const CHUNK_RETRY_ATTEMPTS = 2
const CHUNK_RETRY_DELAY_MS = 400

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

export function lazyRoute<P extends object>(
  loader: () => Promise<{ default: ComponentType<P> }>,
): PreloadableComponent<P> {
  let started: Promise<{ default: ComponentType<P> }> | null = null

  /**
   * Fetch the chunk, retrying a couple of times before giving up.
   *
   * A dynamic import is a network request, and network requests fail
   * transiently — a dropped connection on the field networks this app
   * targets, or, in development, Vite re-optimizing its dependency bundle
   * and briefly serving 504s for modules that are being rebuilt. One retry
   * turns almost all of those into a slightly slower navigation instead of a
   * failure the user ever sees.
   */
  async function attemptLoad(): Promise<{ default: ComponentType<P> }> {
    let lastError: unknown
    for (let attempt = 0; attempt <= CHUNK_RETRY_ATTEMPTS; attempt += 1) {
      try {
        return await loader()
      } catch (error) {
        lastError = error
        if (attempt < CHUNK_RETRY_ATTEMPTS) await wait(CHUNK_RETRY_DELAY_MS * (attempt + 1))
      }
    }
    throw lastError
  }

  function load() {
    if (started === null) {
      started = attemptLoad()
      // CRITICAL: do not cache a failure.
      //
      // React.lazy calls this once and holds whatever it gets. Keeping a
      // REJECTED promise meant that a single transient failure killed the
      // route for the entire life of the tab: every later render, and every
      // retry, was handed the same rejection, so the page stayed blank until
      // the user reloaded the browser. That is exactly the "blank on first
      // attempt, fine after a refresh" symptom — and the idle preloader made
      // it worse, because it could poison a route before the user had even
      // navigated to it.
      //
      // Clearing the slot on rejection means the next attempt genuinely
      // starts over. The `.catch` here is only for that bookkeeping; the
      // rejection itself still propagates to React.lazy and to any
      // preload() caller, so failures are surfaced, not swallowed.
      started.catch(() => {
        started = null
      })
    }
    return started
  }

  const Component = lazy(load) as PreloadableComponent<P>
  Component.preload = load
  return Component
}

/**
 * Chrome/Android exposes the user's connection through `navigator.connection`.
 * It is not in the DOM lib types, and it is absent entirely on iOS Safari and
 * Firefox — so this is read defensively and treated as "no information"
 * whenever it is missing, which means the preload goes ahead. Absent
 * information is not a reason to assume a bad connection.
 */
interface NetworkInformationLike {
  saveData?: boolean
  effectiveType?: string
}

const SLOW_CONNECTION_TYPES = ['slow-2g', '2g']

function shouldPreload(): boolean {
  const connection = (navigator as Navigator & { connection?: NetworkInformationLike }).connection
  if (!connection) return true
  // Data Saver on: the user has explicitly asked us not to speculate with
  // their bytes. Respect that — pages still load on demand, just later.
  if (connection.saveData) return false
  // On 2G a speculative chunk fetch competes with the request the user is
  // actually waiting for. Load on demand instead.
  if (connection.effectiveType && SLOW_CONNECTION_TYPES.includes(connection.effectiveType)) return false
  return true
}

/**
 * Warm a set of route chunks once the browser is idle.
 *
 * Deliberately idle-time and fire-and-forget: it must never compete with the
 * data requests the visible page is waiting on, and a failure to warm a
 * chunk is not an error — the route simply loads normally when opened.
 * Returns a cancel function so a component unmounting mid-schedule does not
 * leave work queued.
 */
export function preloadWhenIdle(preloaders: Array<() => Promise<unknown>>): () => void {
  if (!shouldPreload() || preloaders.length === 0) return () => {}

  let cancelled = false

  /**
   * ONE AT A TIME, not a burst.
   *
   * This used to fire every one of the role's chunks in parallel the moment
   * the browser went idle after login. That is the single heaviest moment of
   * module loading in the app's whole lifetime, and firing it as a
   * simultaneous burst is what made a dev-server dependency re-optimization
   * most likely to land in the middle of it (see vite.config.ts for what
   * that did). Sequentially is just as warm by the time anyone taps a nav
   * link, and it keeps the loader from competing with itself — or with the
   * data requests the visible page is still waiting on.
   */
  const run = async () => {
    for (const preload of preloaders) {
      if (cancelled) return
      try {
        await preload()
      } catch (error) {
        // A failed warm-up is not a user-visible failure: the route retries
        // from scratch when it is actually opened (lazyRoute does not cache
        // rejections), and the error boundary handles it if that fails too.
        // But it is not nothing either — this means chunks are not being
        // served properly — so it is logged rather than silently discarded.
        // Silent discarding is how the blank-page bug hid for so long.
        console.warn('[routes] could not preload a route chunk; it will load on demand', error)
      }
    }
  }

  const idle = (window as Window & { requestIdleCallback?: typeof requestIdleCallback }).requestIdleCallback
  if (typeof idle === 'function') {
    // A generous timeout: better late than competing with first paint.
    const handle = idle(() => void run(), { timeout: 3000 })
    return () => {
      cancelled = true
      const cancelIdle = (window as Window & { cancelIdleCallback?: typeof cancelIdleCallback }).cancelIdleCallback
      if (typeof cancelIdle === 'function') cancelIdle(handle)
    }
  }

  // Safari/Firefox fallback. Long enough to be clear of the first render and
  // its data fetches.
  const timer = window.setTimeout(() => void run(), 1200)
  return () => {
    cancelled = true
    window.clearTimeout(timer)
  }
}
