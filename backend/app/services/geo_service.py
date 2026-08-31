"""
Data-access layer for Phase 6: Smart Geographic Routing & Jurisdiction
Management.

Design choice (per the brief): use the existing administrative hierarchy on
`locations` -- specifically `district`, the coarsest level that's actually
reliable right now -- rather than GPS/radius routing, since latitude/
longitude on `locations` are currently unpopulated. A veterinarian's
service area and an official's jurisdiction are both modeled the same way:
a simple many-to-many "profile <-> district" mapping (`vet_service_areas`,
`official_jurisdictions`), kept deliberately separate from
`profiles.location_id` (a person's own base location is a different concept
from the districts they professionally cover).

Fallback/compatibility rule, used by both vet_case_service.py and
official_service.py: a profile with zero rows in its assignment table is
"unscoped" -- callers should treat that as no restriction at all. This is
what keeps every existing Vet/Official account fully working the moment
this phase ships, with no data migration required (see the migration's own
comment for why no backfill was needed).
"""
from typing import List, Optional, Set

from app.core.supabase_client import get_supabase_admin


class GeoError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def list_districts() -> List[str]:
    """Every district currently known to the system, derived from
    `locations` (there's no separate `districts` reference table) --
    used to populate the service-area/jurisdiction picker on the frontend
    and to validate assignments below."""
    supabase = get_supabase_admin()
    rows = supabase.table("locations").select("district").execute().data or []
    return sorted({row["district"] for row in rows if row.get("district")})


def _validate_districts(districts: List[str]) -> List[str]:
    """Dedupe/clean the input and reject anything that isn't a real,
    known district -- catches typos early with a clear 422 instead of
    silently storing an assignment that will never match any report."""
    cleaned = sorted({d.strip() for d in districts if d and d.strip()})
    known = set(list_districts())
    unknown = [d for d in cleaned if d not in known]
    if unknown:
        raise GeoError(422, f"Unknown district(s): {unknown}. Must be one of the existing reference districts.")
    return cleaned


def get_vet_districts(vet_id: str) -> List[str]:
    supabase = get_supabase_admin()
    rows = supabase.table("vet_service_areas").select("district").eq("vet_id", vet_id).execute().data or []
    return sorted({row["district"] for row in rows})


def set_vet_districts(vet_id: str, districts: List[str]) -> List[str]:
    """Replace-all semantics: the simplest, most explainable way to let a
    vet edit their coverage from a checkbox list on the frontend, without
    needing separate add/remove endpoints."""
    cleaned = _validate_districts(districts)
    supabase = get_supabase_admin()
    supabase.table("vet_service_areas").delete().eq("vet_id", vet_id).execute()
    if cleaned:
        supabase.table("vet_service_areas").insert(
            [{"vet_id": vet_id, "district": d} for d in cleaned]
        ).execute()
    return cleaned


def get_official_districts(official_id: str) -> List[str]:
    supabase = get_supabase_admin()
    rows = (
        supabase.table("official_jurisdictions").select("district").eq("official_id", official_id).execute().data
        or []
    )
    return sorted({row["district"] for row in rows})


def set_official_districts(official_id: str, districts: List[str]) -> List[str]:
    cleaned = _validate_districts(districts)
    supabase = get_supabase_admin()
    supabase.table("official_jurisdictions").delete().eq("official_id", official_id).execute()
    if cleaned:
        supabase.table("official_jurisdictions").insert(
            [{"official_id": official_id, "district": d} for d in cleaned]
        ).execute()
    return cleaned


def districts_covered_by_any_vet() -> Set[str]:
    """Every district that at least one veterinarian has claimed as a
    service area, system-wide. Used for the "no local vet" fallback: a case
    in a district nobody covers stays visible to every vet rather than
    being silently hidden -- see vet_case_service.list_cases."""
    supabase = get_supabase_admin()
    rows = supabase.table("vet_service_areas").select("district").execute().data or []
    return {row["district"] for row in rows}


def district_for_location(location_id: Optional[str]) -> Optional[str]:
    """The district a `locations` row belongs to -- a small shared lookup
    used by Req #14's district-targeted notification routing below (and by
    escalation_service, which captures a report's district onto the
    escalation itself)."""
    if not location_id:
        return None
    supabase = get_supabase_admin()
    row = supabase.table("locations").select("district").eq("id", location_id).maybe_single().execute()
    return row.data["district"] if row and row.data else None


def _recipients_covering_district(profile_role: str, area_table: str, area_id_column: str, district: str) -> List[str]:
    """Shared implementation behind recipients_covering_district and
    officials_covering_district (Req #14 notification routing).

    Reuses the exact same "unscoped or uncovered district" fallback rule
    already used for case/alert *visibility* elsewhere in this backend (see
    this module's docstring, vet_case_service.list_cases,
    official_service._jurisdiction_location_ids): a profile of `profile_role`
    with zero configured districts is unscoped and always included; if NOT
    A SINGLE profile of this role has configured `district` specifically,
    nobody is left out -- every profile of this role is notified rather than
    the notification silently going to no one just because service
    areas/jurisdictions haven't been configured yet.
    """
    supabase = get_supabase_admin()
    profiles = supabase.table("profiles").select("id").eq("role", profile_role).execute().data or []
    all_ids = {p["id"] for p in profiles}
    if not all_ids:
        return []
    areas = (
        supabase.table(area_table)
        .select(f"{area_id_column},district")
        .in_(area_id_column, list(all_ids))
        .execute()
        .data
        or []
    )
    if not areas:
        return sorted(all_ids)
    scoped_ids = {a[area_id_column] for a in areas}
    unscoped_ids = all_ids - scoped_ids
    matching = {a[area_id_column] for a in areas if a["district"] == district}
    if not matching:
        # Nobody of this role currently covers `district` at all -- the same
        # "uncovered district" fallback vet_case_service.list_cases uses for
        # visibility, applied here to notification routing instead.
        return sorted(all_ids)
    return sorted(matching | unscoped_ids)


def recipients_covering_district(role: str, district: str) -> List[str]:
    """Profile ids of VETERINARIAN or PARA_VET accounts that should be
    notified about new activity in `district` -- see
    _recipients_covering_district for the fallback rule."""
    return _recipients_covering_district(role, "vet_service_areas", "vet_id", district)


def officials_covering_district(district: str) -> List[str]:
    """Profile ids of OFFICIAL accounts that should be notified about new
    activity (an escalation, a new surveillance alert) in `district`."""
    return _recipients_covering_district("OFFICIAL", "official_jurisdictions", "official_id", district)
