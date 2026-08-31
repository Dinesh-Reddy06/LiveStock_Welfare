# Backend — Livestock Health Surveillance API

FastAPI backend for Milestone 1 (Farmer Health Report vertical slice). Talks
to the existing Supabase Postgres database using the `service_role` key
(RLS currently has no policies — see project README and the Phase 0/1
discussion for why). Never exposes that key to the frontend.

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

The Triage Engine is pure Python with no external dependencies and is fully
unit tested:

```bash
pytest                      # or: python -m unittest discover -s tests -v
```

The rest of the backend (routers, Supabase access) is exercised via the
`/docs` UI or a tool like `curl`/Postman once a real Supabase Auth JWT is
available — see the project README's demo flow for the expected
signup → report → triage sequence. Automated integration tests against a
live Supabase project are a good addition for a later milestone.

## Module layout

```
app/
  core/       config (env vars) + the Supabase admin client
  auth/       JWT verification -> AuthenticatedUser, role-based dependencies
  models/     Pydantic request/response schemas
  services/   triage_engine.py (pure logic) + surveillance_engine.py (pure
              logic) + Supabase data access
  routers/    HTTP endpoints, thin — delegate to services/
```

Roles: `FARMER`, `VETERINARIAN`, `PARA_VET`, `OFFICIAL` (see
`app/models/profile.VALID_ROLES`). A prior `FIELD_WORKER` role was fully
removed — code, DB role constraint (migration `drop_field_worker_role`),
and every reference/seed script — and must not be reintroduced.

## Address / location model

Every address a user enters (signup, profile edit, an animal/herd/report's
location) is free-text (`village`/`block`/`district`/`state` — see
`app/models/reference.AddressInput`), never a dropdown built from another
user's saved data. The backend resolves it to a `locations` row via
`app/services/geo_service.get_or_create_location` — an exact-text-match
lookup that reuses a row when the address genuinely matches one already on
file (needed for the Community Surveillance engine's clustering), or
inserts a new one otherwise. A caller is only ever re-pointed at a row;
saving a new address never mutates the row they used to point at, so
changing a profile's address can never retroactively change a past
report's location or another record that happens to share a row. Phone
number and address are mandatory on signup for every role
(`ProfileCreate`); a profile created before this requirement (e.g. a
developer's own early test account) is left as-is until it is next edited.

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
