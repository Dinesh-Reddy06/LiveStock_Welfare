"""Data-access layer for `herds`, scoped to the owning farmer — same
ownership-enforcement pattern as app/services/animal_service.py."""
from typing import List

from app.core.supabase_client import get_supabase_admin
from app.models.herd import HerdCreate, HerdOut, HerdUpdate


class HerdNotFoundError(Exception):
    pass


def list_herds(owner_id: str) -> List[HerdOut]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("herds")
        .select("*")
        .eq("owner_id", owner_id)
        .order("created_at", desc=True)
        .execute()
    )
    return [HerdOut(**row) for row in (result.data or [])]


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
    return HerdOut(**result.data)


def create_herd(owner_id: str, payload: HerdCreate) -> HerdOut:
    supabase = get_supabase_admin()
    row = {
        "owner_id": owner_id,
        "location_id": payload.location_id,
        "animal_type": payload.animal_type,
        "herd_name": payload.herd_name,
        "total_count": payload.total_count,
    }
    result = supabase.table("herds").insert(row).execute()
    if not result.data:
        raise RuntimeError("Failed to create herd")
    return HerdOut(**result.data[0])


def update_herd(owner_id: str, herd_id: str, payload: HerdUpdate) -> HerdOut:
    get_herd(owner_id, herd_id)

    supabase = get_supabase_admin()
    row = {
        "location_id": payload.location_id,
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
    return HerdOut(**result.data[0])


def delete_herd(owner_id: str, herd_id: str) -> None:
    get_herd(owner_id, herd_id)
    supabase = get_supabase_admin()
    supabase.table("herds").delete().eq("id", herd_id).eq("owner_id", owner_id).execute()
