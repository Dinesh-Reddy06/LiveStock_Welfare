/**
 * What shows while a route's code chunk is still arriving.
 *
 * This is deliberately NOT a "Loading…" message, and deliberately not
 * full-screen. The single loudest complaint about this app was that ordinary
 * navigation produced a full-page loading state; introducing code splitting
 * would reintroduce exactly that if the fallback were a spinner over the
 * whole window.
 *
 * So three rules:
 *
 *   1. It renders INSIDE the layout (see Layout.tsx — the Suspense boundary
 *      wraps the <Outlet/>, not the app). The header, the nav and the
 *      current page's chrome all stay put; only the content area changes.
 *   2. It is a shape, not a word. A skeleton the size of a page header plus
 *      a card reads as "this is arriving" rather than "something is wrong",
 *      and it holds the scroll position steady instead of collapsing the
 *      page to zero height and bouncing it back.
 *   3. It should almost never be seen at all. Layout preloads the current
 *      role's route chunks during idle time (see utils/lazyRoute.ts), so by
 *      the time someone taps a nav link the chunk is usually already in
 *      memory and the navigation is synchronous.
 *
 * `aria-busy` rather than a live region: this is a visual placeholder for
 * something that is normally instantaneous, and announcing it on every
 * navigation would be noise for a screen-reader user.
 */
export default function RouteFallback() {
  return (
    <div className="route-fallback" aria-busy="true" aria-hidden="true">
      <span className="route-fallback-line route-fallback-title" />
      <span className="route-fallback-line route-fallback-subtitle" />
      <span className="route-fallback-card" />
    </div>
  )
}
