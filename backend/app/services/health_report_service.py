"""
Orchestrates the farmer health-report vertical slice, plus (this phase) the
shared report/case detail view used by both the reporting farmer and an
authorized veterinarian.

    validated request -> look up symptom severities -> run the Triage Engine
    -> insert health_reports -> link report_symptoms -> return urgency + guidance

The Triage Engine itself (app/services/triage_engine.py) has no database or
network dependency and is unit tested on its own; this module is the thin
layer that wires it to Supabase.

Note on atomicity: PostgREST (via supabase-py) does not give us a
multi-statement transaction here without adding a database function, which
is out of scope for this milestone (no DB changes). So if linking symptoms
fails after the report row was already inserted, we best-effort delete the
report we just created rather than leaving an orphaned, symptom-less report
behind. This is a known simplification — a real transaction (e.g. a Postgres
RPC function) would be a good follow-up once DB changes are back on the
table.
"""
import logging
from typing import List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.animal import AnimalOut
from app.models.health_report import (
    CaseUpdateOut,
    HealthReportCreate,
    HealthReportDetail,
    HealthReportListItem,
    HealthReportResponse,
    ReporterContact,
    TriageResult,
)
from app.models.herd import HerdOut
from app.models.reference import LocationOut
from app.services import media_service, profile_service, surveillance_engine
from app.services.triage_engine import SymptomInput, TriageInput, evaluate_triage, guidance_for

logger = logging.getLogger(__name__)


class HealthReportError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def submit_health_report(reporter_id: str, payload: HealthReportCreate) -> HealthReportResponse:
    supabase = get_supabase_admin()

    symptoms_result = (
        supabase.table("symptoms")
        .select("id,code,severity_weight")
        .in_("id", payload.symptom_ids)
        .execute()
    )
    found = {row["id"]: row for row in (symptoms_result.data or [])}
    missing = [sid for sid in payload.symptom_ids if sid not in found]
    if missing:
        raise HealthReportError(422, f"Unknown symptom id(s): {missing}")

    triage_input = TriageInput(
        affected_count=payload.affected_count,
        death_count=payload.death_count,
        symptoms=[
            SymptomInput(code=found[sid]["code"], severity_weight=found[sid]["severity_weight"])
            for sid in payload.symptom_ids
        ],
        condition_trend=payload.condition_trend,
    )
    outcome = evaluate_triage(triage_input)

    report_row = {
        "reporter_id": reporter_id,
        "animal_id": payload.animal_id,
        "herd_id": payload.herd_id,
        "location_id": payload.location_id,
        "animal_type": payload.animal_type,
        "affected_count": payload.affected_count,
        "death_count": payload.death_count,
        "symptoms_started_at": (
            payload.symptoms_started_at.isoformat() if payload.symptoms_started_at else None
        ),
        "condition_trend": payload.condition_trend,
        "description": payload.description,
        "triage_level": outcome.triage_level,
        "risk_score": outcome.risk_score,
    }

    insert_result = supabase.table("health_reports").insert(report_row).execute()
    if not insert_result.data:
        raise HealthReportError(500, "Failed to create health report")
    report = insert_result.data[0]
    report_id = report["id"]

    if payload.symptom_ids:
        link_rows: List[dict] = [
            {"report_id": report_id, "symptom_id": sid} for sid in payload.symptom_ids
        ]
        link_result = supabase.table("report_symptoms").insert(link_rows).execute()
        if not link_result.data:
            supabase.table("health_reports").delete().eq("id", report_id).execute()
            raise HealthReportError(500, "Failed to link symptoms to health report")

    # Community Disease Surveillance & Early Warning: re-scan this report's
    # location for cluster/mortality/spike patterns now that a new real
    # report has landed there. Best-effort and non-blocking by design — a
    # detection-engine failure (or slowness) must never prevent a farmer's
    # report from being saved; it just means that alert refresh waits for
    # the next report at this location, or a manual official recompute.
    try:
        surveillance_engine.run_detection(location_id=report["location_id"])
    except Exception:  # noqa: BLE001 - surveillance is best-effort, see comment above
        logger.warning("Surveillance detection failed for location %s", report["location_id"], exc_info=True)

    triage = TriageResult(
        triage_level=outcome.triage_level,
        risk_score=outcome.risk_score,
        reasons=outcome.reasons,
        guidance=guidance_for(outcome.triage_level),
    )
    return HealthReportResponse(
        id=report_id,
        animal_type=report["animal_type"],
        affected_count=report["affected_count"],
        death_count=report["death_count"],
        status=report["status"],
        triage=triage,
        created_at=report["created_at"],
    )


# ---------------------------------------------------------------------------
# Vet Assistance & Case Management
# ---------------------------------------------------------------------------


def list_reports_for_farmer(farmer_id: str) -> List[HealthReportListItem]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("health_reports")
        .select("id,animal_type,affected_count,death_count,triage_level,status,assigned_vet_id,created_at")
        .eq("reporter_id", farmer_id)
        .order("created_at", desc=True)
        .execute()
    )
    return [HealthReportListItem(**row) for row in (result.data or [])]


def get_report_row(report_id: str) -> Optional[dict]:
    supabase = get_supabase_admin()
    result = supabase.table("health_reports").select("*").eq("id", report_id).maybe_single().execute()
    return result.data if result and result.data else None


def _can_view(report_row: dict, viewer_role: str, viewer_user_id: str) -> bool:
    """Authorization rule for viewing a report/case.

    - Whoever filed the report (a farmer, or a field worker reporting on a
      farmer's behalf — see _REPORTER_ROLES in the router) can always view
      their own submission.
    - A veterinarian can view it only once assistance has been requested
      (status != 'NEW'), and only if it's unclaimed or claimed by them —
      a case another vet has already claimed is not "their" data.
    Anyone else (OFFICIAL — not in scope this phase) is denied.
    """
    if viewer_role in ("FARMER", "FIELD_WORKER"):
        return report_row["reporter_id"] == viewer_user_id
    if viewer_role == "VETERINARIAN":
        if report_row["status"] == "NEW":
            return False
        assigned = report_row.get("assigned_vet_id")
        return assigned is None or assigned == viewer_user_id
    return False


def _fetch_symptom_inputs(report_id: str) -> List[SymptomInput]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("report_symptoms")
        .select("symptoms(code,severity_weight)")
        .eq("report_id", report_id)
        .execute()
    )
    inputs: List[SymptomInput] = []
    for row in result.data or []:
        symptom = row.get("symptoms")
        if symptom:
            inputs.append(SymptomInput(code=symptom["code"], severity_weight=symptom["severity_weight"]))
    return inputs


def _fetch_case_updates(report_id: str) -> List[CaseUpdateOut]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("case_updates")
        .select("id,status,notes,created_at,updated_by")
        .eq("report_id", report_id)
        .order("created_at", desc=False)
        .execute()
    )
    updates: List[CaseUpdateOut] = []
    for row in result.data or []:
        updater = profile_service.get_profile(row["updated_by"]) if row.get("updated_by") else None
        updates.append(
            CaseUpdateOut(
                id=row["id"],
                status=row["status"],
                notes=row.get("notes"),
                updated_by_role=updater.role if updater else None,
                created_at=row["created_at"],
            )
        )
    return updates


def build_report_detail(report_row: dict, viewer_role: str, viewer_user_id: str) -> HealthReportDetail:
    """Assemble the full detail view for an already-authorized caller.

    `triage_level` / `risk_score` are taken as-is from the stored row (the
    historical decision is never recomputed), but `reasons` are not stored
    anywhere in the schema — they're regenerated by re-running the same,
    deterministic Triage Engine against the report's own stored inputs. Same
    inputs always produce the same reasons, so this is safe and avoids a
    schema change just to persist explanation text. See README's
    "reuse the existing evaluation engine" requirement.
    """
    supabase = get_supabase_admin()

    reporter_profile = profile_service.get_profile(report_row["reporter_id"])
    is_reporter = viewer_role in ("FARMER", "FIELD_WORKER") and viewer_user_id == report_row["reporter_id"]
    is_assigned_vet = viewer_role == "VETERINARIAN" and report_row.get("assigned_vet_id") == viewer_user_id
    reporter = ReporterContact(
        full_name=reporter_profile.full_name if reporter_profile else "Unknown",
        phone_number=(
            reporter_profile.phone_number if reporter_profile and (is_reporter or is_assigned_vet) else None
        ),
    )

    location_row = (
        supabase.table("locations").select("*").eq("id", report_row["location_id"]).maybe_single().execute()
    )
    location = LocationOut(**location_row.data) if location_row and location_row.data else None

    animal = None
    if report_row.get("animal_id"):
        animal_row = supabase.table("animals").select("*").eq("id", report_row["animal_id"]).maybe_single().execute()
        if animal_row and animal_row.data:
            animal = AnimalOut(**animal_row.data)

    herd = None
    if report_row.get("herd_id"):
        herd_row = supabase.table("herds").select("*").eq("id", report_row["herd_id"]).maybe_single().execute()
        if herd_row and herd_row.data:
            herd = HerdOut(**herd_row.data)

    symptom_inputs = _fetch_symptom_inputs(report_row["id"])
    triage_input = TriageInput(
        affected_count=report_row["affected_count"],
        death_count=report_row["death_count"],
        symptoms=symptom_inputs,
        condition_trend=report_row.get("condition_trend"),
    )
    recomputed = evaluate_triage(triage_input)
    triage = TriageResult(
        triage_level=report_row["triage_level"] or recomputed.triage_level,
        risk_score=float(report_row["risk_score"] if report_row["risk_score"] is not None else recomputed.risk_score),
        reasons=recomputed.reasons,
        guidance=guidance_for(report_row["triage_level"] or recomputed.triage_level),
    )

    return HealthReportDetail(
        id=report_row["id"],
        reporter=reporter,
        animal_type=report_row["animal_type"],
        affected_count=report_row["affected_count"],
        death_count=report_row["death_count"],
        location=location,
        animal=animal,
        herd=herd,
        symptoms=[s.code for s in symptom_inputs],
        condition_trend=report_row.get("condition_trend"),
        description=report_row.get("description"),
        triage=triage,
        status=report_row["status"],
        assigned_vet_id=report_row.get("assigned_vet_id"),
        media=media_service.list_media_for_report(report_row["id"]),
        case_updates=_fetch_case_updates(report_row["id"]),
        created_at=report_row["created_at"],
        updated_at=report_row["updated_at"],
    )


def get_report_detail(report_id: str, viewer_role: str, viewer_user_id: str) -> HealthReportDetail:
    row = get_report_row(report_id)
    if row is None or not _can_view(row, viewer_role, viewer_user_id):
        # Same "don't leak existence" pattern used by animal/herd services.
        raise HealthReportError(404, "Health report not found.")
    return build_report_detail(row, viewer_role, viewer_user_id)


def request_assistance(report_id: str, farmer_id: str) -> HealthReportDetail:
    row = get_report_row(report_id)
    if row is None or row["reporter_id"] != farmer_id:
        raise HealthReportError(404, "Health report not found.")

    supabase = get_supabase_admin()
    if row["status"] == "NEW":
        update_result = (
            supabase.table("health_reports").update({"status": "UNDER_REVIEW"}).eq("id", report_id).execute()
        )
        if not update_result.data:
            raise HealthReportError(500, "Failed to request veterinary assistance.")
        row = update_result.data[0]
        supabase.table("case_updates").insert(
            {
                "report_id": report_id,
                "updated_by": farmer_id,
                "status": "UNDER_REVIEW",
                "notes": "Farmer requested veterinary assistance.",
            }
        ).execute()
    # else: already requested (or further along) — idempotent no-op, just
    # return the current state rather than erroring on a repeat click.

    return build_report_detail(row, viewer_role="FARMER", viewer_user_id=farmer_id)
