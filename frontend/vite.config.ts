import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

/**
 * THE DUPLICATE-REACT PROBLEM THIS CONFIG EXISTS TO PREVENT
 * =========================================================
 *
 * Symptom: `TypeError: Cannot read properties of null (reading 'useContext')`
 * thrown from a hook in a lazily-loaded page, on the FIRST client-side
 * navigation to that page — and gone after refreshing the same URL.
 *
 * That message is not a missing context value. A missing provider gives you
 * a named error ("No QueryClient set…"). Reading `useContext` off `null`
 * means React's internal `ReactCurrentDispatcher.current` is null, which
 * happens when the module calling the hook is bound to a DIFFERENT COPY of
 * React than the one currently rendering the tree. The copy doing the
 * rendering has a dispatcher; the second copy has never rendered anything,
 * so its dispatcher is still null.
 *
 * Where the second copy came from: Vite's dev server pre-bundles
 * dependencies into `node_modules/.vite/deps/`. When it meets a dependency
 * that was not in that pre-bundle — which is exactly what happens the first
 * time a dynamically-imported route pulls in something new — it RE-OPTIMIZES
 * and serves the rebuilt dependencies from a new, differently-hashed
 * directory. Modules already running in the page still hold the OLD
 * `react.js`; the freshly-loaded route chunk imports the NEW one. Two React
 * module instances now coexist in one page, and any hook called from the
 * newer chunk explodes on the null dispatcher.
 *
 * Refreshing fixes it because a reload throws away every module and loads
 * one consistent set. Then the next never-visited route discovers the next
 * unbundled dependency and it happens again — which is why this looked like
 * "the first action after a fresh load", on any route, rather than a bug in
 * any one page.
 *
 * Two independent guards below, because either alone leaves a gap.
 */
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
  },

  resolve: {
    /**
     * GUARD 1, and the one that actually makes duplication impossible.
     *
     * Every bare `react` / `react-dom` specifier — ours, react-router's,
     * react-i18next's, react-leaflet's, TanStack Query's — resolves to the
     * same file on disk. Without this, a nested or differently-optimized
     * copy can be resolved separately and you get two Reacts even with a
     * clean dependency tree.
     *
     * `react/jsx-runtime` is listed explicitly. Under the automatic JSX
     * transform EVERY component file imports it, so if it ends up resolved
     * or optimized separately from `react` itself, the split runs through
     * the whole application rather than one library.
     */
    dedupe: ['react', 'react-dom', 'react/jsx-runtime'],
  },

  optimizeDeps: {
    /**
     * GUARD 2: make sure the pre-bundle is complete at server START, so the
     * mid-session re-optimization that caused the split never has a reason
     * to run.
     *
     * `entries` widens the dependency scan. Vite crawls from the HTML entry
     * by default, and dependencies reached only through a dynamically
     * imported route module are easy for that crawl to miss — which is
     * precisely the set of dependencies this app defers. Pointing the
     * scanner at every source file means everything is discovered up front.
     */
    entries: ['index.html', 'src/**/*.{ts,tsx}'],

    /**
     * Named explicitly as well, belt and braces. `react` and
     * `react/jsx-runtime` matter most: pre-bundling them together with the
     * libraries that depend on them keeps all of it in one optimized set.
     * react-leaflet is here because it is reached only through the
     * geospatial page's nested dynamic import — the deepest, latest-loading
     * dependency in the app, and the one whose arrival triggered the
     * re-optimization that exposed all of this.
     */
    include: [
      'react',
      'react/jsx-runtime',
      'react-dom',
      'react-dom/client',
      'react-router-dom',
      'react-i18next',
      'i18next',
      '@tanstack/react-query',
      '@supabase/supabase-js',
      'leaflet',
      'react-leaflet',
    ],
  },
})
