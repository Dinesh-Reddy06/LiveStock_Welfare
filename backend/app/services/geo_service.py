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
from app.models.reference import AddressInput, LocationOut


class GeoError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


# ---------------------------------------------------------------------------
# FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026): the write side of the
# per-record own-address model (see app/models/reference.py's AddressInput
# docstring).
#
# `get_or_create_location` is deliberately a find-by-exact-text-match-or-
# insert, NOT "always insert a fresh row": several real, independent things
# in this backend need two records to land on the very same `locations` row
# when they genuinely describe the same real place --
#   - the Community Surveillance & Early Warning engine (surveillance_
#     engine.py) detects a "cluster" by counting multiple health_reports
#     that share one exact location_id; if every report always got its own
#     brand-new row, no two reports could ever be detected as being at the
#     same place, and clustering would silently stop working.
#   - the geospatial risk rollup (req #17) aggregates by village/block/
#     district for the same reason.
# Reusing a row by exact address-text match is safe from a privacy
# standpoint (see AddressInput's docstring) because it is pure server-side
# plumbing -- the client never sees or picks from the set of existing rows,
# only ever supplies their own address text and gets back whichever
# location_id that resolves to.
#
# Equally important: THIS FUNCTION IS THE ONLY WRITE PATH. There is no
# separate "update in place" -- when a caller changes their own profile/
# animal/herd address, the caller is simply re-pointed at whichever row
# (existing or newly created) matches the NEW text; the row they used to
# point at is never mutated. That is what makes "changing your profile
# address never changes your animals/reports/another farmer's records"
# (Requirements Lock V2 section 3) true by construction: two records can
# share a row by coincidence of address text, but nothing ever rewrites a
# row's content out from under whoever else might be pointing at it.
# ---------------------------------------------------------------------------


def get_or_create_location(address: AddressInput) -> str:
    supabase = get_supabase_admin()
    query = (
        supabase.table("locations")
        .select("id")
        .eq("village", address.village)
        .eq("district", address.district)
        .eq("state", address.state)
    )
    query = query.eq("block", address.block) if address.block else query.is_("block", "null")
    existing = query.execute()
    rows = existing.data or []
    if rows:
        return rows[0]["id"]

    row = {
        "village": address.village,
        "block": address.block,
        "district": address.district,
        "state": address.state,
    }
    result = supabase.table("locations").insert(row).execute()
    if not result.data:
        raise GeoError(500, "Failed to save address.")
    return result.data[0]["id"]


def get_location(location_id: Optional[str]) -> Optional[LocationOut]:
    if not location_id:
        return None
    supabase = get_supabase_admin()
    row = supabase.table("locations").select("*").eq("id", location_id).maybe_single().execute()
    return LocationOut(**row.data) if row and row.data else None


_MAX_SERVICE_AREAS = 5


class ServiceAreaError(GeoError):
    """Raised by register_vet_coverage/register_official_jurisdiction when
    the requested coverage is invalid (wrong count, or a village that isn't
    actually inside the declared district)."""


def _normalize_village(value: str) -> str:
    return " ".join(value.strip().split())


def register_vet_coverage(profile_id: str, primary_district: str, service_areas: List[str]) -> None:
    """PHASE 1 (items 3/7/9): registers a Veterinarian/Para-Vet's coverage
    ONCE, at profile creation -- one primary district plus 1-5 service-area
    villages, all necessarily within that same district (there is no
    separate district field per village, so "within the declared district"
    holds by construction rather than needing an external gazetteer to
    check against). Replace-all semantics on the underlying
    `vet_service_areas` table, but this is only ever called once, from
    profile_service.create_profile -- there is deliberately no matching
    "update" entry point anymore (see the prototype location rule: no
    normal editing of a registered service area after signup).

    A vet/para-vet's `get_vet_districts()` (used everywhere case filtering
    already happens) keeps working unchanged: every row this writes shares
    the same `district` value, so the existing "set of covered districts"
    reads back as a single-item set, and the existing unscoped/uncovered
    fallbacks are untouched.
    """
    district = (primary_district or "").strip()
    if not district:
        raise ServiceAreaError(422, "A primary district is required.")

    seen: Set[str] = set()
    villages: List[str] = []
    for raw in service_areas:
        village = _normalize_village(raw)
        if not village:
            continue
        key = village.lower()
        if key in seen:
            continue
        seen.add(key)
        villages.append(village)

    if not (1 <= len(villages) <= _MAX_SERVICE_AREAS):
        raise ServiceAreaError(
            422, f"Provide between 1 and {_MAX_SERVICE_AREAS} service-area villages (got {len(villages)})."
        )

    supabase = get_supabase_admin()
    supabase.table("vet_service_areas").delete().eq("vet_id", profile_id).execute()
    supabase.table("vet_service_areas").insert(
        [{"vet_id": profile_id, "district": district, "village": village} for village in villages]
    ).execute()


def register_official_jurisdiction(profile_id: str, primary_district: str) -> None:
    """PHASE 1 (items 3/10): registers an Official's jurisdiction ONCE, at
    profile creation -- exactly one district (this prototype's maximum),
    display-only thereafter. Replace-all on `official_jurisdictions`, called
    only from profile_service.create_profile."""
    district = (primary_district or "").strip()
    if not district:
        raise ServiceAreaError(422, "A jurisdiction district is required.")
    supabase = get_supabase_admin()
    supabase.table("official_jurisdictions").delete().eq("official_id", profile_id).execute()
    supabase.table("official_jurisdictions").insert({"official_id": profile_id, "district": district}).execute()


def get_primary_district(role: str, profile_id: str) -> Optional[str]:
    """The single district this Vet/Para-Vet/Official registered -- `None`
    for an account that predates this phase (unscoped, sees everything, per
    the existing compatibility fallback) or for a role this doesn't apply
    to. Every row registered for one profile shares the same district (see
    register_vet_coverage/register_official_jurisdiction above), so the
    first one is authoritative."""
    if role in ("VETERINARIAN", "PARA_VET"):
        districts = get_vet_districts(profile_id)
    elif role == "OFFICIAL":
        districts = get_official_districts(profile_id)
    else:
        return None
    return districts[0] if districts else None


def get_service_area_villages(profile_id: str) -> List[str]:
    """The Vet/Para-Vet's own registered service-area villages (req #7/#8/
    #9's "exact registered service area" tier) -- empty for an
    unscoped/legacy account or a non-vet role."""
    supabase = get_supabase_admin()
    rows = (
        supabase.table("vet_service_areas").select("village").eq("vet_id", profile_id).execute().data or []
    )
    return sorted({row["village"] for row in rows if row.get("village")})


def location_priority(
    primary_district: Optional[str],
    service_villages: List[str],
    covered_districts: Set[str],
    case_district: Optional[str],
    case_village: Optional[str],
) -> Optional[int]:
    """PHASE 1 (item 8, vet/para-vet case priority -- also reused by
    officials for consistency): returns a location-priority tier, or `None`
    if the case should be excluded from this account's normal coverage.

    2 -- same district AND an exact match on one of the account's
         registered service-area villages (highest priority).
    1 -- same district, but not an exact village match ("visible with lower
         location priority"); OR the account is unscoped/legacy (no
         registered district at all -- sees everything, unchanged
         compatibility fallback); OR the case's district isn't covered by
         ANY account of this role system-wide (the existing "don't leave an
         uncovered district's cases invisible to everyone" fallback).
    None -- outside the account's declared district, and at least one
         account of this role does cover that district -- excluded from
         normal coverage, per req #8 ("Outside district: exclude").

    Deliberately never decides visibility by village match alone (req #8:
    "Do not rely only on exact village matching") -- district match is
    checked first and is what the exclusion rule is based on; the village
    match only ever raises priority within an already-included case.
    """
    if not primary_district:
        return 1
    if case_district == primary_district:
        village_norm = _normalize_village(case_village or "").lower()
        service_norm = {v.lower() for v in service_villages}
        return 2 if village_norm and village_norm in service_norm else 1
    if not case_district or case_district not in covered_districts:
        return 1
    return None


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
