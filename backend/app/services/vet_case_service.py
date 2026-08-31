"""
Veterinarian-facing case queue: list, claim, and update the status of health
reports that a farmer has requested assistance on.

Reuses `health_reports.status` and the existing `case_updates` table as the
audit trail (see the REPORT_STATUSES mapping comment in
app/models/health_report.py) — no new tables were needed for this. The only
schema change this phase required was the nullable `assigned_vet_id` column
on `health_reports`, used to implement "claim a case" as a simple
compare-and-set: claiming only succeeds while the case is still unclaimed.

PHASE 6 (Smart Geographic Routing): the unclaimed queue is now filtered to a
vet's assigned service-area districts (see geo_service.py). Two fallbacks
keep this simple and safe rather than ever silently hiding a case:
  - A vet with no configured districts is "unscoped" and sees every
    unclaimed case, exactly as before this phase — so an existing vet who
    hasn't set up their service area yet is never locked out.
  - A case in a district that NO vet (system-wide) currently covers stays
    visible to every vet, scoped or not — otherwise it could get stuck with
    nobody able to see or claim it.
A vet's own already-claimed cases are always visible regardless of
district — claiming already happened under the rules in force at the time.

Req #14: claiming a case and updating its status both notify the reporting
farmer (best-effort, non-blocking — same pattern as
surveillance_engine.run_detection's call from submit_health_report; a
notification-write failure must never break claiming/updating a case).
"""
import logging
from typing import Dict, List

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


def _to_list_item(row: dict, vet_id: str) -> VetCaseListItem:
    reporter = profile_service.get_profile(row["reporter_id"])
    location_row = (
        get_supabase_admin()
        .table("locations")
        .select("*")
        .eq("id", row["location_id"])
        .maybe_single()
        .execute()
    )
    return VetCaseListItem(
        id=row["id"],
        reporter_full_name=reporter.full_name if reporter else "Unknown",
        animal_type=row["animal_type"],
        affected_count=row["affected_count"],
        death_count=row["death_count"],
        triage_level=row["triage_level"],
        risk_score=float(row["risk_score"] or 0),
        status=row["status"],
        assigned_to_me=row.get("assigned_vet_id") == vet_id,
        location=LocationOut(**location_row.data) if location_row and location_row.data else None,
        created_at=row["created_at"],
    )


def _district_map(location_ids: List[str]) -> Dict[str, str]:
    location_ids = list({lid for lid in location_ids if lid})
    if not location_ids:
        return {}
    rows = (
        get_supabase_admin()
        .table("locations")
        .select("id,district")
        .in_("id", location_ids)
        .execute()
        .data
        or []
    )
    return {row["id"]: row["district"] for row in rows}


def _filter_to_vets_districts(unclaimed_rows: List[dict], vet_id: str) -> List[dict]:
    """Applies the district scoping + fallback rules described in this
    module's docstring to the unclaimed pool. Never touches "mine" rows —
    those are combined back in by the caller unfiltered."""
    vet_districts = set(geo_service.get_vet_districts(vet_id))
    if not vet_districts:
        return unclaimed_rows  # unscoped vet -> no restriction (compatibility fallback)

    covered = geo_service.districts_covered_by_any_vet()
    districts = _district_map([row["location_id"] for row in unclaimed_rows])
    return [
        row
        for row in unclaimed_rows
        if districts.get(row["location_id"]) in vet_districts or districts.get(row["location_id"]) not in covered
    ]


def list_cases(vet_id: str) -> List[VetCaseListItem]:
    """A vet's queue = unclaimed requests within their service-area
    districts (see _filter_to_vets_districts), plus every case they've
    claimed themselves (any status, so their resolved history stays
    visible, regardless of district)."""
    supabase = get_supabase_admin()

    unclaimed = (
        supabase.table("health_reports")
        .select("*")
        .eq("status", "UNDER_REVIEW")
        .is_("assigned_vet_id", "null")
        .execute()
    )
    mine = supabase.table("health_reports").select("*").eq("assigned_vet_id", vet_id).execute()

    unclaimed_rows = _filter_to_vets_districts(list(unclaimed.data or []), vet_id)
    rows = unclaimed_rows + list(mine.data or [])
    items = [_to_list_item(row, vet_id) for row in rows]
    items.sort(key=lambda item: (-_SEVERITY_RANK.get(item.triage_level, 0), item.created_at))
    return items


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
        if payload.status == "RESOLVED":
            title, message = (
                "Your case has been resolved",
                "The veterinarian handling your report has marked it resolved.",
            )
        else:
            title, message = (
                "Update on your report",
                f"Your report's status was updated to {payload.status}.",
            )
        notification_service.create(row["reporter_id"], "CASE_UPDATE", title, message, related_report_id=report_id)
    except Exception:  # noqa: BLE001 - notifications are best-effort, see module docstring
        logger.warning("Failed to notify farmer of status update for report %s", report_id, exc_info=True)

    return health_report_service.get_report_detail(report_id, viewer_role="VETERINARIAN", viewer_user_id=vet_id)
