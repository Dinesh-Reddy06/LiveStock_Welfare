# Frontend — Livestock Health Surveillance (React + Vite)

React/TypeScript frontend for Milestone 1 (Farmer Health Report vertical
slice). Talks to Supabase Auth directly (public anon key only) for
signup/login, and to the FastAPI backend for everything else.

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
  api/         Supabase Auth client (anon key only) + FastAPI HTTP client
  context/     AuthContext — session, profile, defensive signup flow
  components/  shared UI (SymptomSelector, UrgencyBadge, Layout, ...)
  pages/       one file per screen
  i18n/        English filled in; Telugu/Hindi scaffolded (machine-quality
               first pass — review before relying on them)
```

## Note on verification

`npm install` / `npm run build` were not runnable in the sandbox this was
authored in (no package-registry network access there), so please run
`npm install && npm run build` yourself as the first real build check. The
TypeScript source was structurally verified with the TypeScript compiler
using stand-in type declarations for the missing packages (catches syntax
errors, unresolved JSX, etc.) but that is not a substitute for a real
`npm install` + build.
