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
  services/   triage_engine.py (pure logic) + Supabase data access
  routers/    HTTP endpoints, thin — delegate to services/
```
