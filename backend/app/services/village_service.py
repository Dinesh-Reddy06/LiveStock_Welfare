"""
The canonical village gazetteer, sourced from OpenStreetMap.

WHY THIS EXISTS
---------------
This project had no village list. `app/data/india_admin.json` carries 36
States/UTs and 778 district NAMES and stops there, because that is where
official district-level reference data stops being small enough to bundle.
India has roughly six hundred thousand villages; shipping them is not an
option, and inventing them is worse than not having them.

So villages come from OpenStreetMap — the same data the risk map already
renders, which means a village's marker and the basemap underneath it agree —
and are cached in the `villages` table. Each one gets a stable id and a real
coordinate, which is what makes two things possible that were not before:

  * ASSIGNMENT BY ID. A case's village and a professional's service area are
    compared as ids. No more matching typed addresses, which is how a farmer
    in one Gandamguda ended up measured against a different one.
  * A PICKER MAP THAT STARTS IN THE RIGHT PLACE. The coordinate lets the
    location picker open centred on the village the user just chose instead
    of somewhere in the middle of India.

REFERENCE DATA, NOT USER DATA. Nothing here comes from anybody's registered
address. That distinction is what lets a village dropdown exist at all: the
old "every user's saved location" directory was removed on privacy grounds
and is not coming back, and this is not a reinstatement of it.

GRACEFUL DEGRADATION, same rule as weather: Overpass is a courtesy service
with a rate limit and no uptime guarantee. Every call here is best-effort and
returns a list rather than raising. When Overpass cannot be reached the
dropdown falls back to the villages already on file for that district, and
the user can always type a village that no list contains — a farmer whose
hamlet is missing from OSM must still be able to register.
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Tuple

from app.core.supabase_client import get_supabase_admin
from app.models.reference import VillageOut
from app.services import location_reference

logger = logging.getLogger(__name__)

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Overpass asks for a descriptive User-Agent and is a shared, donated
# resource. A district is fetched at most once (see village_fetch_log), so
# this project's load on it is a handful of queries in total.
OVERPASS_USER_AGENT = (
    "SIH2026-LivestockHealthSurveillance/1.0 "
    "(livestock health surveillance; contact via project repository)"
)
OVERPASS_TIMEOUT_SECONDS = 25

# OSM `place` values worth offering as a "village". `suburb` and `town` are
# included because the addresses this app actually receives are peri-urban as
# often as rural — Gandamguda sits on the edge of Hyderabad, and excluding
# suburbs would have left exactly the users we have with an empty list.
PLACE_TYPES = ("city", "town", "village", "hamlet", "suburb", "neighbourhood")

# A district can legitimately contain a few thousand settlements. This bounds
# both the Overpass response and what a dropdown has to render.
MAX_VILLAGES_PER_DISTRICT = 2000


class VillageError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _overpass_query(state: str, district: str) -> str:
    """Settlements inside one district's administrative boundary.

    Indian districts sit at admin_level 5 or 6 depending on the state, so
    both are accepted. The district is resolved INSIDE the state's own area
    rather than by name alone, because district names repeat across India —
    there is an Aurangabad in Bihar and another in Maharashtra, and a bare
    name lookup would silently pick one.
    """
    safe_state = state.replace('"', '\\"')
    safe_district = district.replace('"', '\\"')
    return f"""
[out:json][timeout:{OVERPASS_TIMEOUT_SECONDS}];
area["boundary"="administrative"]["admin_level"="4"]["name"="{safe_state}"]->.state;
area["boundary"="administrative"]["admin_level"~"^(5|6)$"]["name"="{safe_district}"](area.state)->.district;
node(area.district)["place"~"^({'|'.join(PLACE_TYPES)})$"]["name"];
out body {MAX_VILLAGES_PER_DISTRICT};
""".strip()


def _fetch_from_overpass(state: str, district: str) -> List[dict]:
    """Raw OSM nodes for a district. Returns [] on ANY failure — never raises.

    A failure here is not an error condition for the caller: it means the
    dropdown is thinner than it could be, which the fallback below handles.
    """
    query = _overpass_query(state, district)
    try:
        request = urllib.request.Request(
            OVERPASS_URL,
            data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
            headers={"User-Agent": OVERPASS_USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=OVERPASS_TIMEOUT_SECONDS + 5) as resp:
            if resp.status != 200:
                return []
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError, OSError):
        logger.info("Overpass lookup failed for %s / %s", state, district, exc_info=True)
        return []

    elements = payload.get("elements")
    return elements if isinstance(elements, list) else []


def _rows_from_osm(elements: List[dict], state: str, district: str) -> List[dict]:
    """OSM nodes -> `villages` rows, dropping anything unusable.

    A node with no name is not offerable in a dropdown, and one with no
    coordinate cannot centre a map — both are skipped rather than stored as
    a half-record.
    """
    rows: List[dict] = []
    seen: set = set()
    for element in elements:
        tags = element.get("tags") or {}
        name = (tags.get("name") or "").strip()
        lat, lon = element.get("lat"), element.get("lon")
        osm_id = element.get("id")
        if not name or lat is None or lon is None or osm_id is None:
            continue
        key = (element.get("type", "node"), osm_id)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "osm_type": element.get("type", "node"),
                "osm_id": osm_id,
                "name": location_reference.title_case_name(name) or name,
                "state": state,
                "district": district,
                "latitude": float(lat),
                "longitude": float(lon),
                "place_type": tags.get("place"),
            }
        )
    return rows


def _stored_villages(state: str, district: str) -> List[dict]:
    try:
        return (
            get_supabase_admin()
            .table("villages")
            .select("id,name,state,district,latitude,longitude,place_type")
            .eq("state", state)
            .eq("district", district)
            .order("name")
            .execute()
            .data
            or []
        )
    except Exception:  # noqa: BLE001 - a read failure degrades to "none on file"
        logger.warning("Could not read cached villages for %s / %s", state, district, exc_info=True)
        return []


def _district_was_fetched(state: str, district: str) -> bool:
    """Distinguishes "we looked and OSM had nothing" from "we never looked".

    Without this the code would re-query Overpass on every dropdown open for
    any district that genuinely has no mapped settlements.
    """
    try:
        rows = (
            get_supabase_admin()
            .table("village_fetch_log")
            .select("id")
            .eq("state", state)
            .eq("district", district)
            .limit(1)
            .execute()
            .data
            or []
        )
        return bool(rows)
    except Exception:  # noqa: BLE001
        return False


def _record_fetch(state: str, district: str, count: int) -> None:
    try:
        get_supabase_admin().table("village_fetch_log").upsert(
            {"state": state, "district": district, "village_count": count},
            on_conflict="state,district",
        ).execute()
    except Exception:  # noqa: BLE001 - bookkeeping only
        logger.info("Could not record village fetch for %s / %s", state, district, exc_info=True)


def _villages_from_existing_locations(state: str, district: str) -> List[dict]:
    """LAST RESORT when Overpass is unreachable and nothing is cached.

    Village NAMES already used in this district, so the dropdown is not empty
    on a bad connection. These carry no id — they are suggestions, and
    choosing one is treated exactly like typing the name by hand. Only the
    place name is exposed, never anybody's address.
    """
    try:
        rows = (
            get_supabase_admin()
            .table("locations")
            .select("village")
            .eq("state", state)
            .eq("district", district)
            .execute()
            .data
            or []
        )
    except Exception:  # noqa: BLE001
        return []
    names = sorted({(row.get("village") or "").strip() for row in rows if row.get("village")})
    return [
        {
            "id": None,
            "name": name,
            "state": state,
            "district": district,
            "latitude": None,
            "longitude": None,
            "place_type": None,
        }
        for name in names
    ]


def list_villages(state: Optional[str], district: Optional[str]) -> List[VillageOut]:
    """Villages in one district, for the dependent dropdown.

    Cache-first: a district is fetched from Overpass at most once, ever. The
    canonical state/district names are resolved first so that "rangareddy"
    and "Ranga Reddy" hit the same cache entry rather than triggering a
    second fetch and a second set of rows.
    """
    canonical_state = location_reference.canonical_state(state)
    if not canonical_state:
        return []
    canonical_district = location_reference.canonical_district(canonical_state, district)
    if not canonical_district:
        return []

    cached = _stored_villages(canonical_state, canonical_district)
    if cached:
        return [VillageOut(**row) for row in cached]

    if _district_was_fetched(canonical_state, canonical_district):
        # We have looked before and OSM had nothing to offer. Don't ask again.
        return [VillageOut(**row) for row in _villages_from_existing_locations(canonical_state, canonical_district)]

    rows = _rows_from_osm(
        _fetch_from_overpass(canonical_state, canonical_district), canonical_state, canonical_district
    )
    if rows:
        try:
            get_supabase_admin().table("villages").upsert(rows, on_conflict="osm_type,osm_id").execute()
        except Exception:  # noqa: BLE001 - serve what we fetched even if caching failed
            logger.warning("Could not cache villages for %s / %s", canonical_state, canonical_district, exc_info=True)
        _record_fetch(canonical_state, canonical_district, len(rows))
        cached = _stored_villages(canonical_state, canonical_district)
        if cached:
            return [VillageOut(**row) for row in cached]

    # Overpass unreachable or empty: don't log the attempt as authoritative,
    # so a later request retries once the network is back.
    return [VillageOut(**row) for row in _villages_from_existing_locations(canonical_state, canonical_district)]


def get_villages_by_id(village_ids) -> Dict[str, dict]:
    """Resolve village ids to rows in ONE query."""
    wanted = {vid for vid in village_ids if vid}
    if not wanted:
        return {}
    try:
        rows = (
            get_supabase_admin()
            .table("villages")
            .select("id,name,state,district,latitude,longitude,place_type")
            .in_("id", list(wanted))
            .execute()
            .data
            or []
        )
    except Exception:  # noqa: BLE001
        logger.warning("Could not resolve village ids", exc_info=True)
        return {}
    return {row["id"]: row for row in rows}


def find_village_id(state: Optional[str], district: Optional[str], village: Optional[str]) -> Optional[str]:
    """The canonical village id for a (state, district, name), if one exists.

    Used to link an address that was typed — or that predates this system —
    to the gazetteer, so it becomes eligible for id-based assignment without
    the user having to re-register. Matching is on the normalized name, the
    same rule `locations` dedupes by, so case and spacing variants resolve
    to the same village rather than missing.
    """
    canonical_state = location_reference.canonical_state(state)
    canonical_district = location_reference.canonical_district(canonical_state, district)
    name = location_reference.title_case_name(village)
    if not (canonical_state and canonical_district and name):
        return None

    wanted = location_reference.collapse_whitespace(name).casefold()
    for row in _stored_villages(canonical_state, canonical_district):
        if location_reference.collapse_whitespace(row.get("name") or "").casefold() == wanted:
            return row["id"]
    return None
