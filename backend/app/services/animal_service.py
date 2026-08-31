"""
Data-access layer for `animals`, scoped to the owning farmer.

Every function takes `owner_id` (the authenticated user's id) and filters
or checks against it explicitly — this is where "farmers can only access
their own livestock" is enforced, since RLS has no policies yet (see
app/core/supabase_client.py for why the backend uses service_role).
"""
from typing import List

from app.core.supabase_client import get_supabase_admin
from app.models.animal import AnimalCreate, AnimalOut, AnimalUpdate


class AnimalNotFoundError(Exception):
    pass


def list_animals(owner_id: str) -> List[AnimalOut]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("animals")
        .select("*")
        .eq("owner_id", owner_id)
        .order("created_at", desc=True)
        .execute()
    )
    return [AnimalOut(**row) for row in (result.data or [])]


def get_animal(owner_id: str, animal_id: str) -> AnimalOut:
    supabase = get_supabase_admin()
    result = (
        supabase.table("animals")
        .select("*")
        .eq("id", animal_id)
        .eq("owner_id", owner_id)
        .maybe_single()
        .execute()
    )
    if not result or not result.data:
        raise AnimalNotFoundError(animal_id)
    return AnimalOut(**result.data)


def create_animal(owner_id: str, payload: AnimalCreate) -> AnimalOut:
    supabase = get_supabase_admin()
    row = {
        "owner_id": owner_id,
        "location_id": payload.location_id,
        "animal_type": payload.animal_type,
        "name_or_tag": payload.name_or_tag,
        "date_of_birth": payload.date_of_birth.isoformat() if payload.date_of_birth else None,
        "approximate_age_years": payload.approximate_age_years,
    }
    result = supabase.table("animals").insert(row).execute()
    if not result.data:
        raise RuntimeError("Failed to create animal")
    return AnimalOut(**result.data[0])


def update_animal(owner_id: str, animal_id: str, payload: AnimalUpdate) -> AnimalOut:
    # Confirms ownership first so we return a clean 404 (not a silent
    # no-op) when the animal doesn't exist or belongs to someone else.
    get_animal(owner_id, animal_id)

    supabase = get_supabase_admin()
    row = {
        "location_id": payload.location_id,
        "animal_type": payload.animal_type,
        "name_or_tag": payload.name_or_tag,
        "date_of_birth": payload.date_of_birth.isoformat() if payload.date_of_birth else None,
        "approximate_age_years": payload.approximate_age_years,
    }
    result = (
        supabase.table("animals")
        .update(row)
        .eq("id", animal_id)
        .eq("owner_id", owner_id)
        .execute()
    )
    if not result.data:
        raise RuntimeError("Failed to update animal")
    return AnimalOut(**result.data[0])


def delete_animal(owner_id: str, animal_id: str) -> None:
    get_animal(owner_id, animal_id)
    supabase = get_supabase_admin()
    supabase.table("animals").delete().eq("id", animal_id).eq("owner_id", owner_id).execute()


# ---------------------------------------------------------------------------
# MAJOR PHASE 1: professional (vet/para-vet) read access, on top of the
# owner-only access above. A veterinarian or para-vet reviewing an animal's
# health history is not restricted to animals they happen to own (they own
# none) — see the module docstring's "farmers can only access their own
# livestock" note, which still holds for FARMER callers here.
# OFFICIAL is deliberately excluded: officials work at aggregate/district
# surveillance level only, never individual animal records.
# ---------------------------------------------------------------------------

_PROFESSIONAL_ROLES = ("VETERINARIAN", "PARA_VET")


def get_animal_for_viewer(viewer_role: str, viewer_id: str, animal_id: str) -> AnimalOut:
    supabase = get_supabase_admin()
    result = supabase.table("animals").select("*").eq("id", animal_id).maybe_single().execute()
    if not result or not result.data:
        raise AnimalNotFoundError(animal_id)
    animal = AnimalOut(**result.data)
    if viewer_role == "FARMER":
        if animal.owner_id != viewer_id:
            raise AnimalNotFoundError(animal_id)
    elif viewer_role not in _PROFESSIONAL_ROLES:
        raise AnimalNotFoundError(animal_id)
    return animal


def animal_exists(animal_id: str) -> bool:
    supabase = get_supabase_admin()
    result = supabase.table("animals").select("id").eq("id", animal_id).maybe_single().execute()
    return bool(result and result.data)
