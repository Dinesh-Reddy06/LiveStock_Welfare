"""
Sample collection + laboratory/diagnostic referral (MAJOR PHASE 1, section
F) — a coordination/record-keeping artifact linked to a health report/case,
never a claim that this system performs real laboratory testing or talks to
an actual lab.

Lifecycle:  REQUESTED -> SAMPLE_COLLECTED -> SENT -> RESULT_AVAILABLE

Authorization mirrors vet_case_service.update_status exactly: only the vet
who has actually CLAIMED the case (health_reports.assigned_vet_id == this
vet) may request a referral or move it through its lifecycle — the same
"only the vet actively handling this case" rule already used for case-status
updates, not a new concept. Diagnostic decision authority stays vet-only by
construction — every write path in this module requires a VETERINARIAN
(enforced by the router's require_role), never a para-vet.

Req #14: the requesting vet is notified once a result is actually available
— best-effort/non-blocking, matching the pattern used throughout this
backend.
"""
import logging
from datetime import datetime, timezone
from typing import List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.diagnostics import DiagnosticReferralCreate, DiagnosticReferralOut, DiagnosticReferralStatusUpdate
from app.services import facility_service, health_report_service, notification_service, profile_service

logger = logging.getLogger(__name__)

_TIMESTAMP_COLUMN_FOR_STATUS = {
    "SAMPLE_COLLECTED": "sample_collected_at",
    "SENT": "sent_at",
    "RESULT_AVAILABLE": "result_at",
}


class DiagnosticError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _display_name(profile_id: Optional[str]) -> Optional[str]:
    if not profile_id:
        return None
    profile = profile_service.get_profile(profile_id)
    return profile.full_name if profile else None


def _to_out(row: dict) -> Optional[DiagnosticReferralOut]:
    facility = facility_service.get_facility(row["facility_id"])
    if facility is None:
        return None
    return DiagnosticReferralOut(
        id=row["id"],
        report_id=row["report_id"],
        facility=facility,
        requested_by=row["requested_by"],
        requested_by_name=_display_name(row["requested_by"]),
        status=row["status"],
        sample_type=row.get("sample_type"),
        notes=row.get("notes"),
        result_notes=row.get("result_notes"),
        requested_at=row["requested_at"],
        sample_collected_at=row.get("sample_collected_at"),
        sent_at=row.get("sent_at"),
        result_at=row.get("result_at"),
        updated_at=row["updated_at"],
    )


def _require_assigned_vet(report_id: str, vet_id: str) -> dict:
    row = health_report_service.get_report_row(report_id)
    if row is None or row.get("assigned_vet_id") != vet_id:
        # Same "don't leak existence" pattern as vet_case_service.update_status:
        # a case you haven't claimed looks identical to one that doesn't exist.
        raise DiagnosticError(404, "Health report not found.")
    return row


def request_referral(report_id: str, vet_id: str, payload: DiagnosticReferralCreate) -> DiagnosticReferralOut:
    _require_assigned_vet(report_id, vet_id)
    if facility_service.get_facility(payload.facility_id) is None:
        raise DiagnosticError(422, "Unknown facility.")

    supabase = get_supabase_admin()
    row = {
        "report_id": report_id,
        "facility_id": payload.facility_id,
        "requested_by": vet_id,
        "sample_type": payload.sample_type,
        "notes": payload.notes,
    }
    result = supabase.table("diagnostic_referrals").insert(row).execute()
    if not result.data:
        raise DiagnosticError(500, "Failed to create diagnostic referral.")
    out = _to_out(result.data[0])
    if out is None:
        raise DiagnosticError(500, "Failed to load the newly created referral.")
    return out


def update_referral_status(
    report_id: str, referral_id: str, vet_id: str, payload: DiagnosticReferralStatusUpdate
) -> DiagnosticReferralOut:
    _require_assigned_vet(report_id, vet_id)
    supabase = get_supabase_admin()
    existing = (
        supabase.table("diagnostic_referrals").select("*").eq("id", referral_id).maybe_single().execute()
    )
    if not existing or not existing.data or existing.data["report_id"] != report_id:
        raise DiagnosticError(404, "Diagnostic referral not found.")

    now = _now_iso()
    update_row = {"status": payload.status, _TIMESTAMP_COLUMN_FOR_STATUS[payload.status]: now, "updated_at": now}
    if payload.status == "RESULT_AVAILABLE" and payload.result_notes:
        update_row["result_notes"] = payload.result_notes

    result = supabase.table("diagnostic_referrals").update(update_row).eq("id", referral_id).execute()
    if not result.data:
        raise DiagnosticError(500, "Failed to update diagnostic referral.")
    out = _to_out(result.data[0])
    if out is None:
        raise DiagnosticError(500, "Failed to load the updated referral.")

    if payload.status == "RESULT_AVAILABLE":
        try:
            notification_service.create(
                existing.data["requested_by"],
                "CASE_UPDATE",
                "Diagnostic result available",
                "A result is available for a diagnostic referral you requested.",
                related_report_id=report_id,
                # FINAL REMAINING FIXES pass (issue #3): no dynamic content.
                title_key="notifications.messages.diagnosticResultAvailable.title",
                message_key="notifications.messages.diagnosticResultAvailable.message",
            )
        except Exception:  # noqa: BLE001 - notifications are best-effort, see notification_service docstring
            logger.warning("Failed to notify vet of diagnostic result for referral %s", referral_id, exc_info=True)

    return out


def list_referrals_for_report(report_id: str) -> List[DiagnosticReferralOut]:
    """No authorization check here by design — same pattern as
    media_service.list_media_for_report: callers (health_report_service)
    must confirm the requester can view the report itself first."""
    supabase = get_supabase_admin()
    rows = (
        supabase.table("diagnostic_referrals")
        .select("*")
        .eq("report_id", report_id)
        .order("requested_at", desc=True)
        .execute()
        .data
        or []
    )
    return [out for row in rows if (out := _to_out(row)) is not None]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
