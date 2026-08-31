"""
Data-access layer for `profiles`. Kept separate from the router so the HTTP
concerns (status codes, request/response shapes) stay out of the DB logic.

FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026): a profile's address is
now free-text (village/block/district/state) the caller enters for
themselves, never a dropdown built from other users' saved locations. Each
profile owns exactly one dedicated `locations` row (created once, updated in
place thereafter) — see app/services/geo_service.py's module note on why
this is safe (no address is ever matched/reused across callers). A
Vet/Para-Vet/Official additionally gets their own current district folded
into their service-area/jurisdiction coverage automatically (req #8/#16),
additive only, never overwriting districts they've deliberately added.
"""
from typing import Optional

from app.core.supabase_client import get_supabase_admin
from app.models.profile import Profile, ProfileCreate, ProfileUpdate
from app.services import geo_service

_GEO_AWARE_ROLES = ("VETERINARIAN", "PARA_VET", "OFFICIAL")


def _to_profile(row: dict) -> Profile:
    address = geo_service.get_location(row.get("location_id"))
    return Profile(
        id=row["id"],
        full_name=row["full_name"],
        role=row["role"],
        preferred_language=row["preferred_language"],
        location_id=row.get("location_id"),
        address=address,
        phone_number=row.get("phone_number"),
        created_at=row.get("created_at"),
    )


def get_profile(user_id: str) -> Optional[Profile]:
    supabase = get_supabase_admin()
    result = supabase.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    if result and result.data:
        return _to_profile(result.data)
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

    location_id = geo_service.get_or_create_location(payload.address)

    supabase = get_supabase_admin()
    row = {
        "id": user_id,
        "full_name": payload.full_name,
        "role": payload.role,
        "preferred_language": payload.preferred_language,
        "location_id": location_id,
        "phone_number": payload.phone_number,
    }
    result = supabase.table("profiles").insert(row).execute()
    if not result.data:
        raise RuntimeError("Failed to create profile row")

    if payload.role in _GEO_AWARE_ROLES:
        geo_service.ensure_own_district_coverage(payload.role, user_id, payload.address.district)

    return _to_profile(result.data[0])


def update_profile(user_id: str, payload: ProfileUpdate) -> Profile:
    """Update the caller's own profile (name, language, address, phone).

    `role` is intentionally not editable here — see ProfileUpdate. Callers
    are expected to have already confirmed a profile exists (the router
    depends on `require_profile`), so this raises if the row is somehow
    missing rather than silently creating one.
    """
    supabase = get_supabase_admin()
    existing_row = supabase.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    if not existing_row or not existing_row.data:
        raise RuntimeError("Profile not found for update")

    # Re-point at whichever location matches the NEW address text (existing
    # or freshly created) -- never mutates the row this profile used to
    # point at, so no other profile/animal/herd/report is ever affected by
    # this save. See geo_service.get_or_create_location's module note.
    location_id = geo_service.get_or_create_location(payload.address)

    row = {
        "full_name": payload.full_name,
        "preferred_language": payload.preferred_language,
        "location_id": location_id,
        "phone_number": payload.phone_number,
    }
    result = supabase.table("profiles").update(row).eq("id", user_id).execute()
    if not result.data:
        raise RuntimeError("Failed to update profile row")

    role = existing_row.data.get("role")
    if role in _GEO_AWARE_ROLES:
        geo_service.ensure_own_district_coverage(role, user_id, payload.address.district)

    return _to_profile(result.data[0])
