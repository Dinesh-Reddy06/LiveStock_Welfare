/**
 * BISECT BUILD — this module's dynamic import is temporarily disabled.
 *
 * Normally the risk map is its own preloadable chunk (it is the heaviest view
 * in the app and only officials can open it). For the bisect it is a plain
 * static re-export, so that the application contains NO dynamic imports at
 * all — including this nested one, which was the deepest and latest-loading
 * of them.
 *
 * The `<Suspense>` wrapper in OfficialGeospatialRiskPage is left in place and
 * is harmless: a boundary around a component that never suspends simply
 * renders it. So the page itself needed no change.
 *
 * TO REVERT: restore this file and routes.ts from their pre-bisect versions.
 */
export { default as IndiaRiskMap } from './IndiaRiskMap'
