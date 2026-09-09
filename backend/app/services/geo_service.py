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
import math
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

from app.core import cache
from app.core.supabase_client import get_supabase_admin
from app.models.reference import AddressInput, LocationOut
from app.services import location_reference, village_service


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
    """Resolve an address to a `locations` row id, creating it if new.

    NORMALIZED, not exact-match. This used to compare the typed text
    verbatim, which is how one real village (Gandamguda) ended up as four
    separate rows differing only in letter case and district spelling —
    fragmenting the reports that the surveillance engine and the geospatial
    rollup both group by exact `location_id`.

    Now the address is canonicalized first (official State/UT and district
    names, tidied village casing — see location_reference), and the lookup
    compares on a case/spacing/punctuation-insensitive key. So
    "telangana / rangareddy / gandamguda" and "Telangana / Ranga Reddy /
    Gandamguda" resolve to the SAME row, which is what makes clustering work
    at all.

    Candidate rows are narrowed in SQL by the canonical state and district
    (indexed), then compared on the full normalized key in Python — that
    catches variants the SQL predicate alone would miss without needing a
    generated column.
    """
    canonical = location_reference.canonicalize_address(
        state=address.state,
        district=address.district,
        village=address.village,
        block=address.block,
        locality=getattr(address, "locality", None),
        pincode=getattr(address, "pincode", None),
    )
    wanted_key = location_reference.dedupe_key(
        canonical["state"],
        canonical["district"],
        canonical["village"],
        canonical["block"],
        canonical["locality"],
        canonical["pincode"],
    )

    supabase = get_supabase_admin()
    # Narrow on the district (indexed by idx_locations_lookup) rather than
    # scanning every location, then decide on the normalized key.
    candidates = (
        supabase.table("locations")
        .select("id,village,locality,block,district,state,pincode,village_id")
        .eq("state", canonical["state"])
        .eq("district", canonical["district"])
        .execute()
        .data
        or []
    )
    for candidate in candidates:
        candidate_key = location_reference.dedupe_key(
            candidate.get("state"),
            candidate.get("district"),
            candidate.get("village"),
            candidate.get("block"),
            candidate.get("locality"),
            candidate.get("pincode"),
        )
        if candidate_key == wanted_key:
            return candidate["id"]

    # The gazetteer link is a property of the PLACE, so it belongs on this
    # shared row. The caller's pinned coordinate is not — that is personal to
    # whoever is registering and is stored on their own profile/report row.
    #
    # If the client did not send a village_id (an older client, or a village
    # typed by hand), try to resolve one here, so an address still becomes
    # eligible for id-based assignment without the user doing anything.
    village_id = getattr(address, "village_id", None) or village_service.find_village_id(
        canonical["state"], canonical["district"], canonical["village"]
    )

    row = {
        "village": canonical["village"],
        "locality": canonical["locality"],
        "block": canonical["block"],
        "district": canonical["district"],
        "state": canonical["state"],
        "pincode": canonical["pincode"],
        "village_id": village_id,
    }
    result = supabase.table("locations").insert(row).execute()
    if not result.data:
        raise GeoError(500, "Failed to save address.")
    # A brand-new location can fall inside an official's existing
    # jurisdiction district, so their cached set of location ids is now
    # incomplete — drop those entries (see official_service.
    # _jurisdiction_location_ids).
    cache.invalidate_jurisdictions()
    return result.data[0]["id"]


def get_location(location_id: Optional[str]) -> Optional[LocationOut]:
    if not location_id:
        return None
    row = get_location_rows([location_id]).get(location_id)
    if not row:
        return None
    # `locality`, `block` and `pincode` are optional on `locations`; a row
    # that never had one simply omits the key rather than carrying a null.
    return LocationOut(
        **{
            k: row.get(k)
            for k in ("id", "village", "locality", "block", "district", "state", "pincode", "village_id")
        }
    )


def get_location_rows(location_ids) -> Dict[str, dict]:
    """Resolve many location ids to their rows in ONE query, serving
    whatever is already cached.

    PERFORMANCE: `locations` rows are pure display/grouping data that
    practically every list view and the surveillance engine need, and they
    were being fetched one id at a time — the surveillance engine alone did
    up to four single-row lookups per location per detection run (one per
    detector for the label, plus one for the district when raising an
    alert). Batched and cached here instead.

    Safe to cache because a `locations` row is immutable once written:
    get_or_create_location only ever inserts, and nothing in this backend
    updates village/block/district/state on an existing row (see this
    module's header). The columns that ARE filled in later are
    latitude/longitude/coordinate_precision, by weather_service — which
    reads the row itself and does not go through this cache.
    """
    wanted = {lid for lid in location_ids if lid}
    if not wanted:
        return {}

    resolved, missing = cache.get_cached_locations(wanted)
    if not missing:
        return resolved

    supabase = get_supabase_admin()
    rows = (
        supabase.table("locations")
        .select("id,village,locality,block,district,state,pincode,village_id")
        .in_("id", missing)
        .execute()
        .data
        or []
    )
    fetched = {row["id"]: row for row in rows}
    cache.cache_locations(fetched)
    resolved.update(fetched)
    return resolved


def location_label(location_id: str) -> str:
    """Human-readable "Village, District, State" for alert descriptions."""
    row = get_location_rows([location_id]).get(location_id)
    if not row:
        return "this area"
    return f"{row['village']}, {row['district']}, {row['state']}"


_MAX_SERVICE_AREAS = 5


class ServiceAreaError(GeoError):
    """Raised by register_vet_coverage/register_official_jurisdiction when
    the requested coverage is invalid (wrong count, or a village that isn't
    actually inside the declared district)."""


def _normalize_village(value: str) -> str:
    """Same village tidying as the location write path, so a registered
    service-area village compares equal to the village on a report."""
    return location_reference.title_case_name(value)


class ServiceVillage(NamedTuple):
    """One declared service area, resolved to (name, gazetteer id).

    The id is the part that matters — it is what eligibility compares. The
    name rides along for display, and carries the whole answer only for a
    village the gazetteer does not know.
    """

    name: str
    village_id: Optional[str]


def _coerce_service_village(raw: object) -> Optional[ServiceVillage]:
    """Accept every shape a caller might legitimately have.

    A plain string (an older client, or an internal caller that only has
    names), a mapping, or anything with `.name` / `.village_id` attributes —
    which is what the API model hands over. Returns None for an entry with
    no usable name, so callers can filter blanks without special-casing.
    """
    if isinstance(raw, str):
        name, village_id = raw, None
    elif isinstance(raw, dict):
        name, village_id = str(raw.get("name") or ""), raw.get("village_id")
    else:
        name = str(getattr(raw, "name", "") or "")
        village_id = getattr(raw, "village_id", None)

    normalized = _normalize_village(name)
    if not normalized:
        return None
    return ServiceVillage(normalized, str(village_id) if village_id else None)


def register_vet_coverage(
    profile_id: str, primary_district: str, service_areas: Sequence[object]
) -> None:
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
    # Canonicalized so this vet's declared district matches the district
    # reports are actually filed under -- see canonical_district_name.
    district = canonical_district_name(primary_district)
    if not district:
        raise ServiceAreaError(422, "A primary district is required.")

    seen: Set[str] = set()
    villages: List[ServiceVillage] = []
    for raw in service_areas:
        village = _coerce_service_village(raw)
        if village is None:
            continue
        # Dedupe on the ID when there is one, and only fall back to the name
        # otherwise. Two villages that share a name are two service areas,
        # not a duplicate — collapsing them on text would silently drop half
        # of a professional's declared coverage.
        key = village.village_id or f"name:{village.name.lower()}"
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
        [
            {
                "vet_id": profile_id,
                "district": district,
                "village": village.name,
                "village_id": village.village_id,
            }
            for village in villages
        ]
    ).execute()


def register_official_jurisdiction(profile_id: str, primary_district: str) -> None:
    """PHASE 1 (items 3/10): registers an Official's jurisdiction ONCE, at
    profile creation -- exactly one district (this prototype's maximum),
    display-only thereafter. Replace-all on `official_jurisdictions`, called
    only from profile_service.create_profile."""
    district = canonical_district_name(primary_district)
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
    """The Vet/Para-Vet's registered service-area village NAMES.

    Retained for display and for the legacy matching path only. Assignment
    prefers `get_service_area_village_ids` below — see location_priority.
    """
    supabase = get_supabase_admin()
    rows = (
        supabase.table("vet_service_areas").select("village").eq("vet_id", profile_id).execute().data or []
    )
    return sorted({row["village"] for row in rows if row.get("village")})


def get_service_area_village_ids(profile_id: str) -> Set[str]:
    """The Vet/Para-Vet's service areas as canonical village IDs.

    This is what eligibility is decided on. An id comparison cannot be
    fooled by spelling, casing, or two real places sharing a name — which
    is exactly how a case in one Gandamguda was being measured against a
    professional serving a different one.

    Empty for an unscoped account, for a non-vet role, and for a
    professional who registered before the gazetteer existed. That last
    case is why the text path below still exists.
    """
    supabase = get_supabase_admin()
    rows = (
        supabase.table("vet_service_areas").select("village_id").eq("vet_id", profile_id).execute().data or []
    )
    return {row["village_id"] for row in rows if row.get("village_id")}


# Mean Earth radius. Good to a fraction of a percent at the distances that
# matter here (a professional travelling to a farm), and it needs no
# dependency — which keeps this usable inside the pure ranking logic.
_EARTH_RADIUS_KM = 6371.0088


def haversine_km(
    lat1: Optional[float], lon1: Optional[float], lat2: Optional[float], lon2: Optional[float]
) -> Optional[float]:
    """Great-circle distance in kilometres, or None if either point is absent.

    Returning None rather than a sentinel is deliberate: "we do not know how
    far away this is" and "this is zero kilometres away" must never be
    confused by the ranking, and a magic large number would quietly sort
    unknown-distance professionals last as though they were far away.
    """
    if lat1 is None or lon1 is None or lat2 is None or lon2 is None:
        return None
    try:
        phi1, phi2 = math.radians(float(lat1)), math.radians(float(lat2))
        d_phi = phi2 - phi1
        d_lambda = math.radians(float(lon2) - float(lon1))
    except (TypeError, ValueError):
        return None
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def get_base_coordinates(profile_id: str) -> Tuple[Optional[float], Optional[float]]:
    """A professional's own pinned base (clinic/home), or (None, None).

    Read from `profiles`, NOT from the joined `locations` row: that row is
    shared by everyone registered in the same village, so it can only ever
    hold the village, never this person's clinic. Null for anyone who has
    not pinned — and it stays null rather than falling back to a centroid,
    because a district's centre is not a claim about where a vet works.
    """
    supabase = get_supabase_admin()
    result = (
        supabase.table("profiles")
        .select("latitude, longitude")
        .eq("id", profile_id)
        .maybe_single()
        .execute()
    )
    row = (result.data if result else None) or {}
    return row.get("latitude"), row.get("longitude")


def case_coordinates(
    report_row: Optional[dict], location: Optional[LocationOut]
) -> Tuple[Optional[float], Optional[float]]:
    """Where a case actually happened, most precise source first.

    The report's own pin comes first: the farmer placed it on the incident
    site, which may not be their own farm and may not be the village centre.
    The shared village coordinate is the fallback — coarser, but real. A
    location with no coordinate at all yields (None, None) rather than a
    guess.
    """
    if report_row:
        lat, lon = report_row.get("latitude"), report_row.get("longitude")
        if lat is not None and lon is not None:
            return lat, lon
    if location is not None:
        return getattr(location, "latitude", None), getattr(location, "longitude", None)
    return None, None


def distance_sort_key(distance_km: Optional[float]) -> Tuple[int, float]:
    """Sortable form of a possibly-unknown distance.

    Known distances sort ascending; an unknown distance sorts after all of
    them. That is a statement about CONFIDENCE, not about geography: the
    ranking puts first the cases it can positively confirm are close by, and
    it cannot confirm that for a case or a professional with no coordinate.

    Crucially this only ever reorders candidates that are already equal on
    priority tier and severity, and it never removes anything — an
    unpinned professional still sees every case in their service area, in
    the same relative order as before coordinates existed.
    """
    if distance_km is None:
        return (1, 0.0)
    return (0, distance_km)


def location_priority(
    primary_district: Optional[str],
    service_villages: List[str],
    covered_districts: Set[str],
    case_district: Optional[str],
    case_village: Optional[str],
    *,
    service_village_ids: Optional[Set[str]] = None,
    case_village_id: Optional[str] = None,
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
        return 2 if _serves_village(service_villages, service_village_ids, case_village, case_village_id) else 1
    if not case_district or case_district not in covered_districts:
        return 1
    return None


def _serves_village(
    service_villages: List[str],
    service_village_ids: Optional[Set[str]],
    case_village: Optional[str],
    case_village_id: Optional[str],
) -> bool:
    """Does this professional's service area cover the case's village?

    ID FIRST, and the id answer is final. When both sides carry a gazetteer
    id, that comparison is the whole answer — a match is a match and a
    non-match is a non-match, and the typed names are not consulted at all.
    Falling through to the text on an id MISS would resurrect exactly the
    bug this replaces: two different real villages that happen to share a
    name would compare equal again.

    The text path is reached only when one side has no id — a professional
    who registered before the gazetteer existed, or a case whose village is
    not in OSM. Those rows have to keep working, and the path retires itself
    naturally as accounts re-register.
    """
    if case_village_id and service_village_ids:
        return case_village_id in service_village_ids

    village_norm = _normalize_village(case_village or "").lower()
    service_norm = {v.lower() for v in service_villages}
    return bool(village_norm and village_norm in service_norm)


def list_districts() -> List[str]:
    """Every district currently known to the system, derived from
    `locations` (there's no separate `districts` reference table) --
    used to populate the service-area/jurisdiction picker on the frontend
    and to validate assignments below."""
    supabase = get_supabase_admin()
    rows = supabase.table("locations").select("district").execute().data or []
    return sorted({row["district"] for row in rows if row.get("district")})


def canonical_district_name(value: Optional[str]) -> str:
    """The stored form of a district name for coverage/jurisdiction rows.

    MUST agree with how `locations.district` is written (see
    get_or_create_location), because every case-routing and alert-routing
    query in this backend joins a professional's declared district to a
    report's district by exact string. If a vet registers "Nellore" while
    reports are filed under "Sri Potti Sriramulu Nellore", that vet silently
    sees no cases — so both sides go through the same canonicalization.

    Falls back to the tidied input when the name is unknown or ambiguous,
    which keeps a genuinely new district usable rather than rejecting it.
    """
    resolved = location_reference.canonical_district_unambiguous(value)
    return resolved or location_reference.title_case_name(value)


def _validate_districts(districts: List[str]) -> List[str]:
    """Canonicalize the input, and reject anything that is neither a real
    Indian district nor a district this deployment already has locations in.

    Validation used to check against `list_districts()` alone — the set of
    districts derived from existing `locations` rows — which cannot
    bootstrap (a brand-new deployment knows no districts, so every
    assignment failed) and is not India-wide. The bundled reference snapshot
    is the primary authority now; existing locations are still accepted so
    an unrecognised district already in use never becomes unassignable.
    """
    cleaned = sorted({canonical_district_name(d) for d in districts if d and d.strip()})
    known_reference = {
        district
        for state in location_reference.list_states()
        for district in state["districts"]
    }
    unknown = [d for d in cleaned if d not in known_reference and d not in set(list_districts())]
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
    row = get_location_rows([location_id]).get(location_id)
    return row["district"] if row else None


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
