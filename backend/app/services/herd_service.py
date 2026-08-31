"""Data-access layer for `herds`, scoped to the owning farmer — same
ownership-enforcement pattern as app/services/animal_service.py.

FINAL BUG-FIX pass, req #5: same free-text, per-record own-address handling
as animal_service.py — see that module's docstring."""
from typing import List

from app.core.supabase_client import get_supabase_admin
from app.models.herd import HerdCreate, HerdOut, HerdUpdate
from app.services import geo_service


class HerdNotFoundError(Exception):
    pass


def _to_herd_out(row: dict) -> HerdOut:
    return HerdOut(
        id=row["id"],
        owner_id=row["owner_id"],
        location_id=row["location_id"],
        animal_type=row["animal_type"],
        herd_name=row.get("herd_name"),
        total_count=row["total_count"],
        address=geo_service.get_location(row.get("location_id")),
        created_at=row.get("created_at"),
    )


def list_herds(owner_id: str) -> List[HerdOut]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("herds")
        .select("*")
        .eq("owner_id", owner_id)
        .order("created_at", desc=True)
        .execute()
    )
    return [_to_herd_out(row) for row in (result.data or [])]


def get_herd(owner_id: str, herd_id: str) -> HerdOut:
    supabase = get_supabase_admin()
    result = (
        supabase.table("herds")
        .select("*")
        .eq("id", herd_id)
        .eq("owner_id", owner_id)
        .maybe_single()
        .execute()
    )
    if not result or not result.data:
        raise HerdNotFoundError(herd_id)
    return _to_herd_out(result.data)


def create_herd(owner_id: str, payload: HerdCreate) -> HerdOut:
    location_id = geo_service.get_or_create_location(payload.address)
    supabase = get_supabase_admin()
    row = {
        "owner_id": owner_id,
        "location_id": location_id,
        "animal_type": payload.animal_type,
        "herd_name": payload.herd_name,
        "total_count": payload.total_count,
    }
    result = supabase.table("herds").insert(row).execute()
    if not result.data:
        raise RuntimeError("Failed to create herd")
    return _to_herd_out(result.data[0])


def update_herd(owner_id: str, herd_id: str, payload: HerdUpdate) -> HerdOut:
    get_herd(owner_id, herd_id)
    location_id = geo_service.get_or_create_location(payload.address)

    supabase = get_supabase_admin()
    row = {
        "location_id": location_id,
        "animal_type": payload.animal_type,
        "herd_name": payload.herd_name,
        "total_count": payload.total_count,
    }
    result = (
        supabase.table("herds")
        .update(row)
        .eq("id", herd_id)
        .eq("owner_id", owner_id)
        .execute()
    )
    if not result.data:
        raise RuntimeError("Failed to update herd")
    return _to_herd_out(result.data[0])


def delete_herd(owner_id: str, herd_id: str) -> None:
    get_herd(owner_id, herd_id)
    supabase = get_supabase_admin()
    supabase.table("herds").delete().eq("id", herd_id).eq("owner_id", owner_id).execute()


# ---------------------------------------------------------------------------
# MAJOR PHASE 1: professional (vet/para-vet) read access — mirrors
# animal_service.get_animal_for_viewer/animal_exists exactly. OFFICIAL stays
# excluded: aggregate surveillance only, never individual herd records.
# ---------------------------------------------------------------------------

_PROFESSIONAL_ROLES = ("VETERINARIAN", "PARA_VET")


def get_herd_for_viewer(viewer_role: str, viewer_id: str, herd_id: str) -> HerdOut:
    supabase = get_supabase_admin()
    result = supabase.table("herds").select("*").eq("id", herd_id).maybe_single().execute()
    if not result or not result.data:
        raise HerdNotFoundError(herd_id)
    herd = _to_herd_out(result.data)
    if viewer_role == "FARMER":
        if herd.owner_id != viewer_id:
            raise HerdNotFoundError(herd_id)
    elif viewer_role not in _PROFESSIONAL_ROLES:
        raise HerdNotFoundError(herd_id)
    return herd


def herd_exists(herd_id: str) -> bool:
    supabase = get_supabase_admin()
    result = supabase.table("herds").select("id").eq("id", herd_id).maybe_single().execute()
    return bool(result and result.data)
