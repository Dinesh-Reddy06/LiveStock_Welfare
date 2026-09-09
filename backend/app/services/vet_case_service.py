"""
Veterinarian-facing case queue: list, claim, and update the status of health
reports that a farmer has requested assistance on.

Reuses `health_reports.status` and the existing `case_updates` table as the
audit trail (see the REPORT_STATUSES mapping comment in
app/models/health_report.py) — no new tables were needed for this. The only
schema change this phase required was the nullable `assigned_vet_id` column
on `health_reports`, used to implement "claim a case" as a simple
compare-and-set: claiming only succeeds while the case is still unclaimed.

PHASE 6 (Smart Geographic Routing) / PHASE 1 2026 (location priority): the
unclaimed queue is scoped and ranked by a vet's registered coverage — one
primary district plus up to 5 service-area villages, set once at signup
(see geo_service.register_vet_coverage/.location_priority). Three tiers:
  - Exact service-area village match -> highest priority (tier 2).
  - Same district, not an exact village match -> visible, lower priority
    (tier 1) — also the tier used for a vet with no registered district at
    all ("unscoped", sees everything, unchanged compatibility fallback) and
    for a district NO vet system-wide currently covers (never left stuck
    with nobody able to see/claim it).
  - Outside the vet's declared district, and some other vet does cover that
    district -> excluded from this vet's normal queue entirely.
A vet's own already-claimed cases are always visible regardless of
location — claiming already happened under the rules in force at the time.

Req #14: claiming a case and updating its status both notify the reporting
farmer (best-effort, non-blocking — same pattern as
surveillance_engine.run_detection's call from submit_health_report; a
notification-write failure must never break claiming/updating a case).
"""
import logging
from typing import Dict, List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.health_report import CaseStatusUpdate, HealthReportDetail, VetCaseListItem
from app.models.reference import LocationOut
from app.services import geo_service, health_report_service, notification_service, profile_service

logger = logging.getLogger(__name__)

_SEVERITY_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "URGENT": 3}


class VetCaseError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _reporter_names(reporter_ids: List[str]) -> Dict[str, str]:
    """Batched replacement for calling profile_service.get_profile() once
    per row (PHASE 1 fix, item 2: this was a real N+1 -- one extra query per
    case in the queue). A single `.in_()` lookup covers the whole list."""
    ids = list({rid for rid in reporter_ids if rid})
    if not ids:
        return {}
    rows = get_supabase_admin().table("profiles").select("id,full_name").in_("id", ids).execute().data or []
    return {row["id"]: row["full_name"] for row in rows}


def _locations_map(location_ids: List[str]) -> Dict[str, LocationOut]:
    ids = list({lid for lid in location_ids if lid})
    if not ids:
        return {}
    rows = get_supabase_admin().table("locations").select("*").in_("id", ids).execute().data or []
    return {row["id"]: LocationOut(**row) for row in rows}


def _to_list_item(
    row: dict,
    vet_id: str,
    reporter_names: Dict[str, str],
    locations: Dict[str, LocationOut],
    distance_km: Optional[float] = None,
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
        assigned_to_me=row.get("assigned_vet_id") == vet_id,
        location=locations.get(row["location_id"]),
        created_at=row["created_at"],
        distance_km=distance_km,
    )


def list_cases(vet_id: str) -> List[VetCaseListItem]:
    """A vet's queue = unclaimed requests within (or reachable by the
    fallback rules for) their registered coverage, plus every case they've
    claimed themselves (any status, so their resolved history stays
    visible, regardless of location).

    PHASE 1 (item 8, case filtering/priority): coverage is no longer a flat
    set of districts a vet can freely edit -- it's the district + up to 5
    service-area villages they registered once at signup (see
    geo_service.register_vet_coverage / .location_priority). Each unclaimed
    case gets a location-priority tier (2 = exact service-area village, 1 =
    same district or an uncovered/unscoped fallback, excluded entirely if
    outside the vet's district and someone else does cover it); the final
    list is sorted by that tier, then triage severity, then creation time —
    never by exact village matching alone."""
    supabase = get_supabase_admin()

    unclaimed = (
        supabase.table("health_reports")
        .select("*")
        .eq("status", "UNDER_REVIEW")
        .is_("assigned_vet_id", "null")
        .execute()
    )
    mine = supabase.table("health_reports").select("*").eq("assigned_vet_id", vet_id).execute()

    unclaimed_rows = list(unclaimed.data or [])
    mine_rows = list(mine.data or [])
    locations = _locations_map([row["location_id"] for row in unclaimed_rows + mine_rows])

    primary_district = geo_service.get_primary_district("VETERINARIAN", vet_id)
    service_villages = geo_service.get_service_area_villages(vet_id)
    # Village IDs are what eligibility is actually decided on; the names
    # above remain only for accounts registered before the gazetteer.
    service_village_ids = geo_service.get_service_area_village_ids(vet_id)
    covered_districts = geo_service.districts_covered_by_any_vet()

    def _priority(row: dict) -> "int | None":
        loc = locations.get(row["location_id"])
        return geo_service.location_priority(
            primary_district,
            service_villages,
            covered_districts,
            loc.district if loc else None,
            loc.village if loc else None,
            service_village_ids=service_village_ids,
            case_village_id=getattr(loc, "village_id", None),
        )

    rows_with_priority = [(row, p) for row in unclaimed_rows if (p := _priority(row)) is not None]
    # A vet's own claimed cases are always visible regardless of location —
    # claiming already happened under the rules in force at the time. Give
    # them a priority purely for sort placement (never excluded).
    rows_with_priority += [(row, _priority(row) or 1) for row in mine_rows]

    # Distance RANKS, it never filters. Eligibility above was settled purely
    # by service-area id and district; this only orders cases that already
    # tied on tier and severity, and a vet who has not pinned a base simply
    # gets the previous ordering.
    base_lat, base_lon = geo_service.get_base_coordinates(vet_id)

    def _distance(row: dict) -> "float | None":
        case_lat, case_lon = geo_service.case_coordinates(row, locations.get(row["location_id"]))
        return geo_service.haversine_km(base_lat, base_lon, case_lat, case_lon)

    reporter_names = _reporter_names([row["reporter_id"] for row, _ in rows_with_priority])
    items_with_priority = [
        (_to_list_item(row, vet_id, reporter_names, locations, _distance(row)), priority)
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


def claim_case(report_id: str, vet_id: str) -> HealthReportDetail:
    supabase = get_supabase_admin()
    row = health_report_service.get_report_row(report_id)
    if row is None:
        raise VetCaseError(404, "Case not found.")
    if row["status"] != "UNDER_REVIEW" or row.get("assigned_vet_id") is not None:
        raise VetCaseError(409, "This case is no longer available to claim.")

    update_result = (
        supabase.table("health_reports")
        .update({"assigned_vet_id": vet_id, "status": "INVESTIGATING"})
        .eq("id", report_id)
        .eq("status", "UNDER_REVIEW")
        .is_("assigned_vet_id", "null")
        .execute()
    )
    if not update_result.data:
        # Someone else claimed it between our check and this update.
        raise VetCaseError(409, "This case was just claimed by another veterinarian.")

    supabase.table("case_updates").insert(
        {
            "report_id": report_id,
            "updated_by": vet_id,
            "status": "INVESTIGATING",
            "notes": "Case claimed by veterinarian.",
        }
    ).execute()

    try:
        notification_service.create(
            row["reporter_id"],
            "CASE_UPDATE",
            "A veterinarian is reviewing your report",
            "A veterinarian has started reviewing your health report and may follow up with next steps.",
            related_report_id=report_id,
            # FINAL REMAINING FIXES pass (issue #3): no dynamic content in
            # this one, so a plain key with no params.
            title_key="notifications.messages.vetReviewing.title",
            message_key="notifications.messages.vetReviewing.message",
        )
    except Exception:  # noqa: BLE001 - notifications are best-effort, see module docstring
        logger.warning("Failed to notify farmer of case claim for report %s", report_id, exc_info=True)

    return health_report_service.get_report_detail(report_id, viewer_role="VETERINARIAN", viewer_user_id=vet_id)


def update_status(report_id: str, vet_id: str, payload: CaseStatusUpdate) -> HealthReportDetail:
    supabase = get_supabase_admin()
    row = health_report_service.get_report_row(report_id)
    if row is None or row.get("assigned_vet_id") != vet_id:
        raise VetCaseError(404, "Case not found.")

    update_result = supabase.table("health_reports").update({"status": payload.status}).eq("id", report_id).execute()
    if not update_result.data:
        raise VetCaseError(500, "Failed to update case status.")

    supabase.table("case_updates").insert(
        {
            "report_id": report_id,
            "updated_by": vet_id,
            "status": payload.status,
            "notes": payload.notes,
        }
    ).execute()

    try:
        # FINAL REMAINING FIXES pass (issue #3): `payload.status` is one of
        # this project's own fixed status codes (never free text a person
        # typed), so it's safe to hand to the frontend as an interpolation
        # param -- same as every other status code already rendered via the
        # existing `status.*` translation keys elsewhere in the app.
        if payload.status == "RESOLVED":
            title, message = (
                "Your case has been resolved",
                "The veterinarian handling your report has marked it resolved.",
            )
            title_key, message_key, params = (
                "notifications.messages.caseResolved.title",
                "notifications.messages.caseResolved.message",
                None,
            )
        else:
            title, message = (
                "Update on your report",
                f"Your report's status was updated to {payload.status}.",
            )
            title_key, message_key, params = (
                "notifications.messages.caseStatusUpdated.title",
                "notifications.messages.caseStatusUpdated.message",
                {"status": payload.status},
            )
        notification_service.create(
            row["reporter_id"],
            "CASE_UPDATE",
            title,
            message,
            related_report_id=report_id,
            title_key=title_key,
            message_key=message_key,
            params=params,
        )
    except Exception:  # noqa: BLE001 - notifications are best-effort, see module docstring
        logger.warning("Failed to notify farmer of status update for report %s", report_id, exc_info=True)

    return health_report_service.get_report_detail(report_id, viewer_role="VETERINARIAN", viewer_user_id=vet_id)
