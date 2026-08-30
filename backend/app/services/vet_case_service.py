"""
Veterinarian-facing case queue: list, claim, and update the status of health
reports that a farmer has requested assistance on.

Reuses `health_reports.status` and the existing `case_updates` table as the
audit trail (see the REPORT_STATUSES mapping comment in
app/models/health_report.py) — no new tables were needed for this. The only
schema change this phase required was the nullable `assigned_vet_id` column
on `health_reports`, used to implement "claim a case" as a simple
compare-and-set: claiming only succeeds while the case is still unclaimed.
"""
from typing import List

from app.core.supabase_client import get_supabase_admin
from app.models.health_report import CaseStatusUpdate, HealthReportDetail, VetCaseListItem
from app.models.reference import LocationOut
from app.services import health_report_service, profile_service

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


def list_cases(vet_id: str) -> List[VetCaseListItem]:
    """A vet's queue = unclaimed requests, plus every case they've claimed
    themselves (any status, so their resolved history stays visible)."""
    supabase = get_supabase_admin()

    unclaimed = (
        supabase.table("health_reports")
        .select("*")
        .eq("status", "UNDER_REVIEW")
        .is_("assigned_vet_id", "null")
        .execute()
    )
    mine = supabase.table("health_reports").select("*").eq("assigned_vet_id", vet_id).execute()

    rows = list(unclaimed.data or []) + list(mine.data or [])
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

    return health_report_service.get_report_detail(report_id, viewer_role="VETERINARIAN", viewer_user_id=vet_id)
