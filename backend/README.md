# Backend — Livestock Health Surveillance API

FastAPI backend for the full platform: farmer reporting, vet/para-vet case
management, admin verification, and official community surveillance. Talks
to the Supabase Postgres database using the `service_role` key. RLS is
enabled with no policies (deliberate deny-all) on every table — nothing
reaches them except this backend, which does its own role and jurisdiction
checks. The `service_role` key is never exposed to the frontend.

## Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt   # includes requirements.txt + pytest

cp .env.example .env
# then edit .env and fill in:
#   SUPABASE_URL                 (Project Settings -> API)
#   SUPABASE_SERVICE_ROLE_KEY    (Project Settings -> API — keep secret!)
#   SUPABASE_ANON_KEY            (Project Settings -> API)
```

## Run

```bash
uvicorn app.main:app --reload --port 8000
```

Visit `http://localhost:8000/docs` for interactive API docs, and
`http://localhost:8000/health` for a plain liveness check.

## Test

```bash
pytest                      # or: python -m unittest discover -s tests -v
```

436 tests. The triage and surveillance engines are pure Python with no
external dependencies and are unit tested directly; everything else runs
against an in-memory `FakeSupabase` (`tests/fake_supabase.py`) that
exercises the real production service functions the routers call, just not
the HTTP layer itself.

Two test files are worth knowing about:

- `test_individual_vs_community.py` guards the separation described in the
  project README — a single household can never raise a community alert, no
  matter how severe their own reports are.
- `test_query_efficiency.py` asserts on the **number of Supabase round
  trips** a request makes, not just on the values it returns, so a
  reintroduced N+1 fails a test rather than only showing up as a slow demo.

Automated integration tests against a live Supabase project are still a
good addition for a later milestone.

## Module layout

```
app/
  core/       config (env vars), the Supabase admin client, the in-process
              TTL cache, and the parallel-read helper
  auth/       JWT verification -> AuthenticatedUser, role-based dependencies
  data/       india_admin.json — canonical states/districts/centroids/aliases
  models/     Pydantic request/response schemas
  services/   triage_engine.py and surveillance_engine.py (pure logic),
              location_reference.py (pure normalization), plus the Supabase
              data-access services
  routers/    HTTP endpoints, thin — delegate to services/
```

Roles: `FARMER`, `VETERINARIAN`, `PARA_VET`, `OFFICIAL`, `ADMIN` (see
`app/models/profile.VALID_ROLES`). `ADMIN` is never selectable at signup and
is provisioned directly at the database level. A prior `FIELD_WORKER` role
was fully removed — code, DB role constraint (migration
`drop_field_worker_role`), and every reference/seed script — and must not be
reintroduced.

## Request cost

Two Supabase round trips used to run on *every* authenticated request before
that request's own queries: verifying the token, and loading the caller's
profile. Both are now served from `app/core/cache.py`, an in-process TTL
cache. The token entry is additionally bounded by the JWT's own `exp`, so a
cached identity can never outlive its token; the `exp` is read without
verifying the signature, and is only ever used to *shorten* a TTL.

Auth dependencies are declared as plain `def`, not `async def`, so FastAPI
runs them in the threadpool — the Supabase client is synchronous and
blocking, and calling it from the event loop stalled every concurrent
request. Both halves of that fix must stay.

Official endpoints push jurisdiction scoping into SQL (`_scoped`) rather
than fetching whole tables and filtering in Python, and independent reads
run concurrently via `app/core/parallel.gather` (reads only).

## Address / location model

Every address a user enters (signup, an animal/herd/report's location) is
entered by that user — never chosen from a dropdown built from other users'
saved data. State and district come from dependent dropdowns backed by the
canonical reference snapshot (`GET /reference/admin-areas`); the village is
free text.

The backend resolves an address to a `locations` row via
`app/services/geo_service.get_or_create_location`, which **canonicalizes
first, then matches**: state and district are resolved against
`app/data/india_admin.json` (exact → casefolded → squashed → alias), the
query is narrowed by the canonical state/district in SQL, and the match is
made on a normalized `dedupe_key`. This is what stops `nellore`, `Nellore `
and `NELLORE` from becoming three separate villages and fragmenting a real
cluster — which was a live bug before this pass.

A `uq_locations_normalized` constraint enforces it at the database level. It
was added only *after* the existing rows were canonicalized and duplicates
merged, with a pre-merge snapshot of every absorbed row kept in
`locations_merge_audit`.

Duplicate locations are never merged by similarity heuristic. A merge
requires canonical/reference/geographic evidence or an explicit
administrative correction — village names that merely look alike may well be
different places.

A caller is only ever re-pointed at a row; saving a new address never
mutates the row they used to point at, so changing a profile's address can
never retroactively change a past report's location or another record that
happens to share a row. Phone number and address are mandatory on signup for
every role (`ProfileCreate`).

Coverage tables (`vet_service_areas.district`, `official_jurisdictions.district`)
are canonicalized on registration for the same reason: a jurisdiction stored
as `nellore` against locations stored as `Nellore` would silently show that
official zero cases.

## Weather

`weather_service.py` fetches from Open-Meteo (no API key needed) and caches
readings in `weather_observations`. It is best-effort by construction: every
external call and every write is wrapped, so a failure here can only ever
produce `None`/omitted fields and can never block reporting, triage,
veterinary assistance, or surveillance.

Two consumer shapes, matching the two UI surfaces:

- `get_weather_context(location_id)` — one location's current reading plus
  advisories and health risks. Backs the farmer dashboard.
- `summarize_environment_history(rows, window_days, ...)` — a **pure**
  function turning stored observations into `EnvironmentalTrends` for the
  official Trends page. It omits days with no reading rather than emitting
  them as zero, reports rainfall as the largest single reading rather than a
  sum, and carries observation/location counts so coverage can be stated
  instead of implied.

Weather never feeds the triage or surveillance engines. That is asserted by
a test, not just by convention.

## Diagnostic centers / labs

Represented by the existing `facilities` table — `POST /facilities` lets a
Veterinarian, Para-Vet, or Official register one (name, type, address,
phone). `GET /facilities?district=` scopes results to the caller's own
district; when none are registered there yet, the frontend shows an
explicit "no registered diagnostic centers in this district" state rather
than falling back to an unrelated district's list.

## Demo / test data

`scripts/seed_demo_surveillance_data.py` seeds a realistic, fully
functional demo dataset directly through the real service layer (never a
shortcut) — see the script's own module docstring for full details. Run
from `backend/` with your `.env` pointed at a development Supabase
project:

```bash
python -m scripts.seed_demo_surveillance_data --yes
```

It is idempotent (safe to re-run) and creates, additively, never touching
any real account or data:

- Three "Demo Village" locations with health reports tuned to trigger each
  of the three early-warning alert types (symptom cluster, high mortality,
  unusual increase).
- A second demo district with everyday case volume, an animal and a herd,
  vaccination/treatment records, two demo diagnostic facilities, and one
  report carried through the full case lifecycle (assistance requested ->
  claimed -> diagnostic referral -> field visit note -> official
  escalation).
- A third demo district covered *only* by new synthetic accounts (never
  the real Veterinarian/Official), demonstrating district-scoped
  notification routing, plus 8 new, genuinely-loginable demo accounts:

  | Role | Email | Password |
  |---|---|---|
  | Farmer | `demo.farmer.priya@sih2026-demo.test` | `Demo@12345` |
  | Farmer | `demo.farmer.arjun@sih2026-demo.test` | `Demo@12345` |
  | Farmer | `demo.farmer.lakshmi@sih2026-demo.test` | `Demo@12345` |
  | Veterinarian | `demo.vet.kavya@sih2026-demo.test` | `Demo@12345` |
  | Veterinarian | `demo.vet.rahul@sih2026-demo.test` | `Demo@12345` |
  | Veterinarian | `demo.vet.meera@sih2026-demo.test` | `Demo@12345` |
  | Official | `demo.official.suresh@sih2026-demo.test` | `Demo@12345` |
  | Para-Vet | `demo.paravet.anita@sih2026-demo.test` | `Demo@12345` |

  **TEST/DEMO ONLY** — every one of these accounts has `full_name` prefixed
  `[DEMO]` and an email on the reserved, non-deliverable `.test` TLD, so
  they are never mistaken for a real user. Do not reuse this password for
  a real account.
