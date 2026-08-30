"""
Server-side Supabase client, using the service_role key.

SECURITY: the service_role key bypasses Row Level Security entirely. It must
never be sent to the React frontend or logged. It is loaded here only from
the backend's own environment (backend/.env, gitignored) and used only from
backend code.

Because Phase 0 found that RLS is enabled on every table but no policies
exist yet (i.e. `anon`/`authenticated` currently get zero rows on every
table), this backend deliberately uses service_role and enforces
role/ownership checks itself in Python (see app/auth/dependencies.py and the
service layer) rather than relying on RLS. Designing real RLS policies is a
follow-up task, tracked separately — not done in this milestone.
"""
from functools import lru_cache

from supabase import Client, create_client

from app.core.config import get_settings


@lru_cache
def get_supabase_admin() -> Client:
    settings = get_settings()
    return create_client(settings.supabase_url, settings.supabase_service_role_key)
