"""
Para-veterinary worker case support queue (MAJOR PHASE 1, section A/H).

A para-vet never claims a case the way a veterinarian does (there's no
"assigned para-vet" concept — `health_reports.assigned_vet_id` is, and
stays, veterinarian-only) — they provide broad field support on any case
that has had assistance requested, which is exactly `_can_view`'s PARA_VET
rule in health_report_service.py.

PHASE 1 (item 8/9): location scoping reuses the same `vet_service_areas`
table and geo_service.location_priority ranking as vet_case_service.py --
nothing about that table/those functions is veterinarian-specific. A
para-vet registers the same shape at signup (one primary district + 1-5
service-area villages, see geo_service.register_vet_coverage), and gets the
same three-tier outcome: an exact service-area village is highest priority,
same-district-but-not-that-village is lower priority but visible, outside
the district is excluded (unless nobody covers that district, or this
account never registered coverage at all -- the same "unscoped" fallback
used everywhere else in this backend).
"""
from typing import List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.health_report import VetCaseListItem
from app.services import geo_service, health_report_service
from app.models.reference import LocationOut

_ACTIVE_STATUSES = ("UNDER_REVIEW", "INVESTIGATING", "RESOLVED")
_SEVERITY_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "URGENT": 3}


def _reporter_names(reporter_ids: List[str]) -> dict:
    """Batched replacement for a per-row profile_service.get_profile() call
    (PHASE 1 fix, item 2: this was a real N+1)."""
    ids = list({rid for rid in reporter_ids if rid})
    if not ids:
        return {}
    rows = get_supabase_admin().table("profiles").select("id,full_name").in_("id", ids).execute().data or []
    return {row["id"]: row["full_name"] for row in rows}


def _locations_map(location_ids: List[str]) -> dict:
    ids = list({lid for lid in location_ids if lid})
    if not ids:
        return {}
    rows = get_supabase_admin().table("locations").select("*").in_("id", ids).execute().data or []
    return {row["id"]: LocationOut(**row) for row in rows}


def _to_list_item(
    row: dict, reporter_names: dict, locations: dict, distance_km: Optional[float] = None
) -> VetCaseListItem:
    return VetCaseListItem(
        id=row["id"],
        reporter_full_name=reporter_names.get(row["reporter_id"], "Unknown"),
        animal_type=row["animal_type"],
        affected_count=row["affected_count"],
        death_count=row["death_count"],
        triage_level=row["triage_level"],
        risk_score=float(row["risk_score"] or 0),
        status=row["status"],
        # Meaningless for a para-vet (they're never "assigned") — always
        # False, matching the field's documented "claimed by this vet"
        # meaning, which never applies to this role.
        assigned_to_me=False,
        location=locations.get(row["location_id"]),
        created_at=row["created_at"],
        distance_km=distance_km,
    )


def list_cases(para_vet_id: str) -> List[VetCaseListItem]:
    """PHASE 1 (item 8/9): identical location-priority model to
    vet_case_service.list_cases -- a para-vet's registered primary district
    + up to 5 service-area villages rank (and, for a different district that
    someone else covers, exclude) each case. Unlike a vet's queue, there is
    no separate "mine" carve-out (a para-vet never claims a case), so every
    active case just gets a priority tier and is sorted by it."""
    supabase = get_supabase_admin()
    rows = supabase.table("health_reports").select("*").in_("status", list(_ACTIVE_STATUSES)).execute().data or []
    locations = _locations_map([row["location_id"] for row in rows])

    primary_district = geo_service.get_primary_district("PARA_VET", para_vet_id)
    service_villages = geo_service.get_service_area_villages(para_vet_id)
    # Village IDs are what eligibility is actually decided on; the names
    # above remain only for accounts registered before the gazetteer.
    service_village_ids = geo_service.get_service_area_village_ids(para_vet_id)
    covered_districts = geo_service.districts_covered_by_any_vet()

    rows_with_priority = []
    for row in rows:
        loc = locations.get(row["location_id"])
        priority = geo_service.location_priority(
            primary_district,
            service_villages,
            covered_districts,
            loc.district if loc else None,
            loc.village if loc else None,
            service_village_ids=service_village_ids,
            case_village_id=getattr(loc, "village_id", None),
        )
        if priority is not None:
            rows_with_priority.append((row, priority))

    # Same rule as the vet queue: eligibility was already settled by
    # service-area id and district above; distance only orders cases that
    # tied on tier and severity, and never removes one.
    base_lat, base_lon = geo_service.get_base_coordinates(para_vet_id)

    def _distance(row: dict) -> Optional[float]:
        case_lat, case_lon = geo_service.case_coordinates(row, locations.get(row["location_id"]))
        return geo_service.haversine_km(base_lat, base_lon, case_lat, case_lon)

    reporter_names = _reporter_names([row["reporter_id"] for row, _ in rows_with_priority])
    items_with_priority = [
        (_to_list_item(row, reporter_names, locations, _distance(row)), priority)
        for row, priority in rows_with_priority
    ]
    items_with_priority.sort(
        key=lambda pair: (
            -pair[1],
            -_SEVERITY_RANK.get(pair[0].triage_level, 0),
            geo_service.distance_sort_key(pair[0].distance_km),
            pair[0].created_at,
        )
    )
    return [item for item, _ in items_with_priority]


def add_field_visit_note(report_id: str, para_vet_id: str, payload) -> "health_report_service.HealthReportDetail":
    """Thin passthrough to health_report_service.add_field_visit_note --
    kept here so the router only ever imports para_vet_service, matching
    the rest of this module's pattern. `payload` is a
    models.health_report.FieldVisitNoteCreate (see that model for the
    structured vaccination/first-aid fields, req #12/#13)."""
    return health_report_service.add_field_visit_note(
        report_id,
        para_vet_id,
        payload.notes,
        vaccination_given=payload.vaccination_given,
        vaccine_name=payload.vaccine_name,
        vaccination_date=payload.vaccination_date,
        vaccination_notes=payload.vaccination_notes,
        first_aid_given=payload.first_aid_given,
        first_aid_details=payload.first_aid_details,
        first_aid_date=payload.first_aid_date,
        other_treatment_given=payload.other_treatment_given,
        other_treatment_details=payload.other_treatment_details,
        other_treatment_date=payload.other_treatment_date,
    )
