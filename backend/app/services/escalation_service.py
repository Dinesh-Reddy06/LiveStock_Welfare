"""
Case escalation (MAJOR PHASE 1, section G) — a minimal, auditable "this case
needs official attention" flag on top of existing Vet Case Management.

Creation is vet-only and requires the SAME "you must have actually claimed
this case" rule as diagnostic referrals/case-status updates (see
diagnostic_service.py's docstring) — escalation is a serious-case decision,
never a para-vet action, per the brief.

Official-side visibility reuses the exact jurisdiction-scoping pattern
official_service.py already established for alerts: a district is captured
on the escalation itself at creation time, an official with zero configured
jurisdiction districts is "unscoped" and sees every escalation (the same
day-one compatibility fallback used everywhere else in this backend), and a
scoped official asking for an escalation outside their districts gets a
plain 404 — never a 403 — so jurisdiction can't be probed by trying ids.

This module never converts an escalation into a surveillance alert, and
never auto-creates one — the existing surveillance_engine remains the only
population-level detection mechanism (see its own docstring); escalation is
strictly a single-case, human-triggered signal.

Req #14: creating an escalation notifies every official covering its
district (targeted, not a broadcast — see geo_service.officials_covering_
district); a status change on it notifies the vet who raised it. Both are
best-effort/non-blocking, matching the pattern used throughout this backend.
"""
import logging
from datetime import datetime, timezone
from typing import List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.escalation import (
    CaseEscalationCreate,
    CaseEscalationDetail,
    CaseEscalationListItem,
    CaseEscalationOut,
    CaseEscalationStatusUpdate,
)
from app.models.reference import LocationOut
from app.models.surveillance import ContributingReportSummary
from app.services import geo_service, health_report_service, notification_service, profile_service

logger = logging.getLogger(__name__)


class EscalationError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _display_name(profile_id: Optional[str]) -> Optional[str]:
    if not profile_id:
        return None
    profile = profile_service.get_profile(profile_id)
    return profile.full_name if profile else None


def _to_out(row: dict) -> CaseEscalationOut:
    return CaseEscalationOut(
        id=row["id"],
        report_id=row["report_id"],
        escalated_by=row["escalated_by"],
        escalated_by_name=_display_name(row["escalated_by"]),
        district=row["district"],
        reason=row["reason"],
        status=row["status"],
        resolution_notes=row.get("resolution_notes"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def create_escalation(report_id: str, vet_id: str, payload: CaseEscalationCreate) -> CaseEscalationOut:
    report_row = health_report_service.get_report_row(report_id)
    if report_row is None or report_row.get("assigned_vet_id") != vet_id:
        raise EscalationError(404, "Health report not found.")

    supabase = get_supabase_admin()
    location_row = (
        supabase.table("locations").select("district").eq("id", report_row["location_id"]).maybe_single().execute()
    )
    district = location_row.data["district"] if location_row and location_row.data else "Unknown"

    row = {"report_id": report_id, "escalated_by": vet_id, "district": district, "reason": payload.reason}
    result = supabase.table("case_escalations").insert(row).execute()
    if not result.data:
        raise EscalationError(500, "Failed to escalate case.")
    escalation = result.data[0]

    try:
        officials = geo_service.officials_covering_district(district)
        notification_service.create_for_many(
            officials,
            "ALERT",
            f"Case escalated in {district}",
            payload.reason,
            related_report_id=report_id,
            # FINAL REMAINING FIXES pass (issue #3): only the TITLE gets a
            # key here -- `district` is safe to interpolate, but the
            # message is `payload.reason`, the escalating vet's own
            # free-text words. There is no sensible way to "translate" a
            # specific person's own sentence with a template key, so it's
            # deliberately left as message_key=None -- the frontend then
            # falls back to rendering it exactly as-is, same as before this
            # pass, which is the CORRECT handling for authored text, not a
            # gap. Never changes escalation logic itself (who can escalate,
            # when, or district resolution) -- only what's passed here.
            title_key="notifications.messages.caseEscalated.title",
            params={"district": district},
        )
    except Exception:  # noqa: BLE001 - notifications are best-effort, see notification_service docstring
        logger.warning("Failed to notify officials of escalation for report %s", report_id, exc_info=True)

    return _to_out(escalation)


def list_escalations_for_report(report_id: str) -> List[CaseEscalationOut]:
    """No authorization check here by design — same pattern as
    diagnostic_service.list_referrals_for_report: callers must confirm the
    requester can view the report itself first."""
    supabase = get_supabase_admin()
    rows = (
        supabase.table("case_escalations")
        .select("*")
        .eq("report_id", report_id)
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )
    return [_to_out(row) for row in rows]


# -- official-side queue ---------------------------------------------------


def list_escalations(official_id: str, status: Optional[str] = None) -> List[CaseEscalationListItem]:
    supabase = get_supabase_admin()
    districts = geo_service.get_official_districts(official_id)
    query = supabase.table("case_escalations").select("*")
    if status:
        query = query.eq("status", status)
    rows = query.execute().data or []
    if districts:
        rows = [r for r in rows if r["district"] in districts]

    report_ids = list({r["report_id"] for r in rows})
    reports_by_id = {}
    if report_ids:
        report_rows = supabase.table("health_reports").select("*").in_("id", report_ids).execute().data or []
        reports_by_id = {r["id"]: r for r in report_rows}

    location_ids = {r["location_id"] for r in reports_by_id.values() if r.get("location_id")}
    locations_by_id = {}
    for lid in location_ids:
        loc = supabase.table("locations").select("*").eq("id", lid).maybe_single().execute()
        if loc and loc.data:
            locations_by_id[lid] = LocationOut(**loc.data)

    items: List[CaseEscalationListItem] = []
    for row in rows:
        report = reports_by_id.get(row["report_id"])
        items.append(
            CaseEscalationListItem(
                **_to_out(row).model_dump(),
                location=locations_by_id.get(report["location_id"]) if report else None,
                triage_level=report.get("triage_level") if report else None,
                animal_type=report.get("animal_type") if report else None,
            )
        )
    _STATUS_RANK = {"OPEN": 0, "ACKNOWLEDGED": 1, "RESOLVED": 2}
    items.sort(key=lambda i: (_STATUS_RANK.get(i.status, 0), i.created_at), reverse=False)
    return items


def get_escalation_detail(official_id: str, escalation_id: str) -> CaseEscalationDetail:
    supabase = get_supabase_admin()
    row = supabase.table("case_escalations").select("*").eq("id", escalation_id).maybe_single().execute()
    if not row or not row.data:
        raise EscalationError(404, "Escalation not found.")
    escalation_row = row.data

    districts = geo_service.get_official_districts(official_id)
    if districts and escalation_row["district"] not in districts:
        raise EscalationError(404, "Escalation not found.")

    report_row = health_report_service.get_report_row(escalation_row["report_id"])
    report_summary = None
    location = None
    if report_row is not None:
        report_summary = ContributingReportSummary(
            id=report_row["id"],
            animal_type=report_row["animal_type"],
            affected_count=report_row["affected_count"],
            death_count=report_row["death_count"],
            triage_level=report_row.get("triage_level"),
            condition_trend=report_row.get("condition_trend"),
            created_at=report_row["created_at"],
        )
        location_row = (
            supabase.table("locations").select("*").eq("id", report_row["location_id"]).maybe_single().execute()
        )
        location = LocationOut(**location_row.data) if location_row and location_row.data else None

    return CaseEscalationDetail(escalation=_to_out(escalation_row), report=report_summary, location=location)


def update_escalation_status(
    official_id: str, escalation_id: str, payload: CaseEscalationStatusUpdate
) -> CaseEscalationDetail:
    # Reuses get_escalation_detail's own existence + jurisdiction check.
    detail = get_escalation_detail(official_id, escalation_id)
    supabase = get_supabase_admin()
    # No DB trigger bumps updated_at for this table (unlike health_reports /
    # alerts, which have trg_*_updated_at) — set it explicitly here.
    update_row = {"status": payload.status, "updated_at": datetime.now(timezone.utc).isoformat()}
    if payload.resolution_notes:
        update_row["resolution_notes"] = payload.resolution_notes
    supabase.table("case_escalations").update(update_row).eq("id", escalation_id).execute()

    try:
        notification_service.create(
            detail.escalation.escalated_by,
            "CASE_UPDATE",
            "Escalation status updated",
            f"Your escalation is now {payload.status}."
            + (f" {payload.resolution_notes}" if payload.resolution_notes else ""),
            related_report_id=detail.escalation.report_id,
            # FINAL REMAINING FIXES pass (issue #3): title has no dynamic
            # content, so it gets a full key. The message can carry the
            # official's own free-text resolution_notes appended -- same
            # reasoning as create_escalation above, message_key is
            # deliberately left unset so it falls back to the raw text.
            title_key="notifications.messages.escalationStatusUpdated.title",
        )
    except Exception:  # noqa: BLE001 - notifications are best-effort, see notification_service docstring
        logger.warning("Failed to notify vet of escalation status change %s", escalation_id, exc_info=True)

    return get_escalation_detail(official_id, escalation_id)
