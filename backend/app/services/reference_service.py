"""Read-only reference data (`symptoms`, `locations`) used to populate form
pickers on the frontend. No writes happen here."""
from typing import List

from app.core.supabase_client import get_supabase_admin
from app.models.reference import LocationOut, SymptomOut


def list_symptoms() -> List[SymptomOut]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("symptoms")
        .select("id,code,category,severity_weight")
        .order("category")
        .order("code")
        .execute()
    )
    return [SymptomOut(**row) for row in (result.data or [])]


def list_locations() -> List[LocationOut]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("locations")
        .select("id,village,block,district,state")
        .order("state")
        .order("district")
        .order("village")
        .execute()
    )
    return [LocationOut(**row) for row in (result.data or [])]
