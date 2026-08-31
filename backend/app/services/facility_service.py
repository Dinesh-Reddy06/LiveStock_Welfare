"""
Read-only reference data for `facilities` (MAJOR PHASE 1, section E) —
diagnostic laboratories, veterinary dispensaries, and hospitals/clinics.

Never hardcoded on the frontend: every facility comes from this table.
Relevance/filtering is district-based (see app/services/geo_service.py's
docstring on why — coordinates on `locations` aren't reliably populated),
optionally narrowed to the caller's own district via `?district=`.
"""
from typing import List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.facility import FacilityOut
from app.models.reference import LocationOut


def _to_facility_out(row: dict, location: Optional[LocationOut]) -> Optional[FacilityOut]:
    if location is None:
        return None
    return FacilityOut(
        id=row["id"],
        name=row["name"],
        facility_type=row["facility_type"],
        location=location,
        phone_number=row.get("phone_number"),
        notes=row.get("notes"),
        created_at=row.get("created_at"),
    )


def list_facilities(district: Optional[str] = None) -> List[FacilityOut]:
    supabase = get_supabase_admin()
    rows = supabase.table("facilities").select("*").execute().data or []
    facilities: List[FacilityOut] = []
    for row in rows:
        location_row = (
            supabase.table("locations").select("*").eq("id", row["location_id"]).maybe_single().execute()
        )
        location = LocationOut(**location_row.data) if location_row and location_row.data else None
        facility = _to_facility_out(row, location)
        if facility is not None:
            facilities.append(facility)
    if district:
        facilities = [f for f in facilities if f.location.district == district]
    facilities.sort(key=lambda f: (f.location.district, f.facility_type, f.name))
    return facilities


def get_facility(facility_id: str) -> Optional[FacilityOut]:
    supabase = get_supabase_admin()
    row = supabase.table("facilities").select("*").eq("id", facility_id).maybe_single().execute()
    if not row or not row.data:
        return None
    location_row = (
        supabase.table("locations").select("*").eq("id", row.data["location_id"]).maybe_single().execute()
    )
    location = LocationOut(**location_row.data) if location_row and location_row.data else None
    return _to_facility_out(row.data, location)
