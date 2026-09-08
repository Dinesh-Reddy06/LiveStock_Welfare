"""Read-only reference data used to populate form pickers on the frontend.
No writes happen here."""
from typing import List

from app.core.supabase_client import get_supabase_admin
from app.models.reference import AdminAreaOut, LocationOut, SymptomOut
from app.services import location_reference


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


def list_admin_areas() -> List[AdminAreaOut]:
    """Every Indian State/UT with its districts, from the bundled snapshot.

    PRIVACY: this is STATIC reference data shipped with the application — it
    contains no user data whatsoever. It is deliberately not the same thing
    as the `GET /reference/locations` and `/reference/districts` endpoints a
    previous pass removed: those exposed a browsable directory of every
    user's own saved address, which is why they are gone and stay gone (see
    routers/reference.py). Serving the official administrative vocabulary
    reveals nothing about anybody.

    PERFORMANCE: one response (~22 KB) covers every dropdown in the app, and
    the frontend caches it for a day — so the address form costs one request
    per session rather than a lookup per keystroke or per state change.
    """
    return [AdminAreaOut(**state) for state in location_reference.list_states()]
