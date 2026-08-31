"""
Para-veterinary worker case support queue (MAJOR PHASE 1, section A/H).

A para-vet never claims a case the way a veterinarian does (there's no
"assigned para-vet" concept — `health_reports.assigned_vet_id` is, and
stays, veterinarian-only) — they provide broad field support on any case
that has had assistance requested, which is exactly `_can_view`'s PARA_VET
rule in health_report_service.py. District scoping reuses
`vet_service_areas` as-is (it's just a `profile_id <-> district` mapping;
nothing about that table or geo_service.get_vet_districts/set_vet_districts
is veterinarian-specific) — a para-vet with configured districts sees cases
in them, one with none configured is "unscoped" and sees everything, the
same compatibility fallback used everywhere else in this backend.
"""
from typing import List

from app.core.supabase_client import get_supabase_admin
from app.models.health_report import VetCaseListItem
from app.services import geo_service, health_report_service, profile_service
from app.models.reference import LocationOut

_ACTIVE_STATUSES = ("UNDER_REVIEW", "INVESTIGATING", "RESOLVED")
_SEVERITY_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "URGENT": 3}


def _to_list_item(row: dict) -> VetCaseListItem:
    reporter = profile_service.get_profile(row["reporter_id"])
    location_row = (
        get_supabase_admin().table("locations").select("*").eq("id", row["location_id"]).maybe_single().execute()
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
        # Meaningless for a para-vet (they're never "assigned") — always
        # False, matching the field's documented "claimed by this vet"
        # meaning, which never applies to this role.
        assigned_to_me=False,
        location=LocationOut(**location_row.data) if location_row and location_row.data else None,
        created_at=row["created_at"],
    )


def list_cases(para_vet_id: str) -> List[VetCaseListItem]:
    supabase = get_supabase_admin()
    rows = supabase.table("health_reports").select("*").in_("status", list(_ACTIVE_STATUSES)).execute().data or []

    districts = set(geo_service.get_vet_districts(para_vet_id))
    if districts:
        location_ids = list({row["location_id"] for row in rows if row.get("location_id")})
        district_by_location = {}
        if location_ids:
            loc_rows = supabase.table("locations").select("id,district").in_("id", location_ids).execute().data or []
            district_by_location = {r["id"]: r["district"] for r in loc_rows}
        rows = [row for row in rows if district_by_location.get(row["location_id"]) in districts]

    items = [_to_list_item(row) for row in rows]
    items.sort(key=lambda item: (-_SEVERITY_RANK.get(item.triage_level, 0), item.created_at))
    return items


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
    )
