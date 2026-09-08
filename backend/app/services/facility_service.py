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
from app.models.facility import FacilityCreate, FacilityOut
from app.models.reference import LocationOut
from app.services import geo_service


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
        # Canonicalize the FILTER, not just the stored value. Districts are
        # stored under their official name (see geo_service.
        # get_or_create_location), so a caller passing the everyday name --
        # "Nellore" for "Sri Potti Sriramulu Nellore" -- would otherwise
        # match nothing and the vet would be told there are no labs in their
        # own district.
        wanted = geo_service.canonical_district_name(district)
        facilities = [f for f in facilities if f.location.district == wanted]
    facilities.sort(key=lambda f: (f.location.district, f.facility_type, f.name))
    return facilities


def create_facility(payload: FacilityCreate) -> FacilityOut:
    """FINAL BUG-FIX pass, req #10: lightweight self-service registration of
    a diagnostic center/lab (or dispensary/hospital/clinic) — its own fresh
    `locations` row, never matched against or shared with anyone else's
    address. This is deliberately minimal (no approval workflow, no
    dedicated dashboard) — a directory entry any professional can add so
    Vet diagnostics has real, district-appropriate centers to route to
    instead of preloaded fixtures."""
    location_id = geo_service.get_or_create_location(payload.address)
    supabase = get_supabase_admin()
    row = {
        "name": payload.name,
        "facility_type": payload.facility_type,
        "location_id": location_id,
        "phone_number": payload.phone_number,
        "notes": payload.notes,
    }
    result = supabase.table("facilities").insert(row).execute()
    if not result.data:
        raise RuntimeError("Failed to register facility")
    facility = get_facility(result.data[0]["id"])
    if facility is None:
        raise RuntimeError("Failed to load the newly registered facility")
    return facility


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
