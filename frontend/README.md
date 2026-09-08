# Frontend — Livestock Health Surveillance (React + Vite)

React/TypeScript frontend for the full platform. Talks to Supabase Auth
directly (public anon key only) for signup/login, and to the FastAPI backend
for everything else.

## Setup

```bash
cd frontend
npm install

cp .env.example .env
# then edit .env and fill in:
#   VITE_SUPABASE_URL        (Project Settings -> API)
#   VITE_SUPABASE_ANON_KEY   (Project Settings -> API — the PUBLIC anon key
#                              only; never put the service_role key here)
#   VITE_API_BASE_URL        (default http://localhost:8000 is correct for
#                              local development)
```

## Run

```bash
npm run dev
```

Opens on `http://localhost:5173`. The backend (see `../backend/README.md`)
must be running for anything beyond the login/signup screens to work.

## Try it

1. Sign up as a farmer (`/signup`).
2. If profile setup fails partway (e.g. flaky network), you'll land on
   `/finish-setup` with a clear retry — this is intentional, see
   `src/context/AuthContext.tsx` and `src/pages/FinishSetupPage.tsx`.
3. From the dashboard, "Report a health issue" → fill the form → submit.
4. You should see an urgency badge, plain-language guidance, and the
   specific reasons behind that urgency level.

## Module layout

```
src/
  api/         Supabase Auth client (anon key only), FastAPI HTTP client,
               the shared TanStack Query client, cache keys, and one typed
               hook per server resource
  context/     AuthContext — session, profile, defensive signup flow
  components/  shared UI (SymptomSelector, UrgencyBadge, Layout, ...)
  pages/       one file per screen
  utils/       lazyRoute (code splitting + preloading), riskScale, formatters
  routes.ts    the code-split route registry
  i18n/        en / hi / te — Hindi and Telugu should be reviewed by a
               fluent speaker before a public demo
```

## Data fetching

Every server read goes through a hook in `src/api/hooks.ts`, backed by one
shared TanStack Query cache (`src/api/queryClient.ts`). Two policy points
matter more than the rest:

- **`refetchOnWindowFocus` is off.** Returning to the tab must never
  re-request everything on screen. Reconnecting after a dropout does
  refresh — that is a real signal; merely focusing a tab is not.
- **Mutations invalidate, they do not reload.** A write updates the affected
  cache entries; nothing calls `window.location.reload()` anywhere in this
  codebase.

There is exactly one full-screen loading state (`AppBootSplash`), shown once
on a cold start while the session and profile resolve. Everything else loads
in place. If you are adding a screen, do not introduce a second one.

## Code splitting

Routes are split per page (`src/routes.ts`) so each role downloads roughly
its own share — a farmer never fetches the official analytics screens or the
India risk map. Because splitting alone would put a network round trip in
front of every navigation, `Layout` warms the current role's chunks during
**idle time** after first paint (`src/utils/lazyRoute.ts`), skipping it
entirely on Data Saver or a 2G connection.

Adding a page means adding it to `src/routes.ts`, and adding it to that
role's entry in `ROLE_ROUTE_CHUNKS` if it is somewhere users go often. A
nested dynamic import inside a page (like the risk map) is *not* warmed by
warming the page — hoist it into its own module and name it explicitly, as
`IndiaRiskMapLazy.ts` does.

## Note on verification

`npm install` / `npm run build` are not runnable in the sandbox this was
authored in (no package-registry network access there), so **please run
`npm install && npm run build` yourself as the first real build check** —
`@tanstack/react-query` in particular has been added to `package.json` but
never installed here. The source was checked statically for unresolved
imports, unused imports/locals (matching `noUnusedLocals`), missing i18n
keys across all three locales, and balanced delimiters — useful, but not a
substitute for `tsc`.
