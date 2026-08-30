"""
Data-access layer for `profiles`. Kept separate from the router so the HTTP
concerns (status codes, request/response shapes) stay out of the DB logic.
"""
from typing import Optional

from app.core.supabase_client import get_supabase_admin
from app.models.profile import Profile, ProfileCreate, ProfileUpdate


def get_profile(user_id: str) -> Optional[Profile]:
    supabase = get_supabase_admin()
    result = supabase.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    if result and result.data:
        return Profile(**result.data)
    return None


def create_profile(user_id: str, payload: ProfileCreate) -> Profile:
    """Create the profile row for an already-authenticated Supabase Auth user.

    Idempotent: if a profile already exists for this user (e.g. the frontend
    retried after a network blip), returns the existing row instead of
    erroring — this matters for the defensive signup-retry flow on the
    frontend (see frontend/src/pages/FinishSetupPage.tsx).
    """
    existing = get_profile(user_id)
    if existing is not None:
        return existing

    supabase = get_supabase_admin()
    row = {
        "id": user_id,
        "full_name": payload.full_name,
        "role": payload.role,
        "preferred_language": payload.preferred_language,
        "location_id": payload.location_id,
        "phone_number": payload.phone_number,
    }
    result = supabase.table("profiles").insert(row).execute()
    if not result.data:
        raise RuntimeError("Failed to create profile row")
    return Profile(**result.data[0])


def update_profile(user_id: str, payload: ProfileUpdate) -> Profile:
    """Update the caller's own profile (name, language, location, phone).

    `role` is intentionally not editable here — see ProfileUpdate. Callers
    are expected to have already confirmed a profile exists (the router
    depends on `require_profile`), so this raises if the row is somehow
    missing rather than silently creating one.
    """
    supabase = get_supabase_admin()
    row = {
        "full_name": payload.full_name,
        "preferred_language": payload.preferred_language,
        "location_id": payload.location_id,
        "phone_number": payload.phone_number,
    }
    result = supabase.table("profiles").update(row).eq("id", user_id).execute()
    if not result.data:
        raise RuntimeError("Failed to update profile row")
    return Profile(**result.data[0])
