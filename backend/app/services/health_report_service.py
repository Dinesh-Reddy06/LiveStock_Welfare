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
from datetime import datetime, timezone
from typing import Callable, List, Optional

from app.core.parallel import gather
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
from app.services import geo_service, media_service, notification_service, profile_service, surveillance_engine
from app.services.triage_engine import SymptomInput, TriageInput, evaluate_triage, guidance_for

logger = logging.getLogger(__name__)


class HealthReportError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


# Type of the optional scheduler a caller can pass to defer surveillance
# detection: anything with FastAPI BackgroundTasks' `add_task(fn, *args)`
# shape. Kept structural (a plain callable) so the service layer never has to
# import FastAPI.
Scheduler = Callable[..., None]


def _run_surveillance(location_id: str, schedule: Optional[Scheduler]) -> None:
    """Refresh community alerts for `location_id`, deferred when possible.

    Always swallows its own failures: surveillance is best-effort and must
    never surface as an error on the farmer's submit request.
    """

    def _detect() -> None:
        try:
            surveillance_engine.run_detection(location_id=location_id)
        except Exception:  # noqa: BLE001 - best-effort, see submit_health_report
            logger.warning("Surveillance detection failed for location %s", location_id, exc_info=True)

    if schedule is not None:
        schedule(_detect)
    else:
        _detect()


def _group_size_for(supabase, payload: HealthReportCreate) -> Optional[int]:
    """How many animals the reported group contains, for the individual
    triage engine's proportion rules.

    A herd report uses the herd's own `total_count`; a single-animal report
    has a group of exactly one. A report linked to neither (which the schema
    allows) returns None, and the proportion rules are simply skipped rather
    than assuming a denominator.

    Best-effort: if the herd row cannot be read, triage still runs on the
    absolute counts exactly as it did before this input existed.
    """
    if payload.herd_id:
        try:
            row = (
                supabase.table("herds")
                .select("total_count")
                .eq("id", payload.herd_id)
                .maybe_single()
                .execute()
            )
            if row and row.data:
                return row.data.get("total_count")
        except Exception:  # noqa: BLE001 - a missing denominator must never fail a report
            logger.info("Could not read herd size for herd %s", payload.herd_id, exc_info=True)
        return None
    if payload.animal_id:
        return 1
    return None


def _symptom_duration_days(symptoms_started_at) -> Optional[int]:
    """Whole days between the reported symptom onset and now.

    None when the farmer did not give a start date, or gave one in the
    future (a typo) — in both cases the duration rule is skipped rather than
    acting on a value we do not trust.
    """
    if not symptoms_started_at:
        return None
    started = symptoms_started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    delta_days = (datetime.now(timezone.utc) - started).days
    return delta_days if delta_days >= 0 else None


def submit_health_report(
    reporter_id: str,
    payload: HealthReportCreate,
    schedule: Optional[Scheduler] = None,
) -> HealthReportResponse:
    supabase = get_supabase_admin()

    # Two independent reads, issued together: the symptom severities this
    # report cites, and the size of the group the animals came from.
    symptoms_result, group_size = gather(
        lambda: supabase.table("symptoms")
        .select("id,code,severity_weight")
        .in_("id", payload.symptom_ids)
        .execute(),
        lambda: _group_size_for(supabase, payload),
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
        # Individual triage only: the denominator is this farmer's OWN group,
        # never anything community-level.
        herd_size=group_size,
        symptom_duration_days=_symptom_duration_days(payload.symptoms_started_at),
    )
    outcome = evaluate_triage(triage_input)

    # FINAL BUG-FIX pass, req #3/#6: the incident location is entered by the
    # farmer for THIS report, completely independent of their profile
    # address (never touched here). It resolves to whichever `locations`
    # row matches this exact address text -- reusing one if two reports
    # genuinely describe the same real place (required for the Community
    # Surveillance engine's clustering, and the geospatial risk rollup, to
    # work at all -- see geo_service.get_or_create_location's module note),
    # or creating a fresh row otherwise. Never a dropdown of anyone else's
    # saved address.
    location_id = geo_service.get_or_create_location(payload.address)

    report_row = {
        "reporter_id": reporter_id,
        "animal_id": payload.animal_id,
        "herd_id": payload.herd_id,
        "location_id": location_id,
        # WHERE THIS INCIDENT WAS. Its own coordinate, because a farmer can
        # report from somewhere other than their registered farm — and when
        # they do, assignment must follow the CASE, not the reporter. Stored
        # on the report rather than on the shared `locations` row for the
        # same reason a profile's pin is: that row belongs to the village,
        # not to this one incident.
        "latitude": payload.address.latitude,
        "longitude": payload.address.longitude,
        "coordinate_precision": "USER_PINNED" if payload.address.latitude is not None else None,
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
    # report has landed there.
    #
    # PERFORMANCE: a detection pass costs roughly 8-15 Supabase round trips
    # (reports, symptoms, an alerts lookup and a location label per detector,
    # plus link/notification writes). Running it inline used to make the
    # farmer wait for all of it before "submit" returned, which is why
    # reporting felt slow. `schedule` lets the caller hand it to FastAPI's
    # BackgroundTasks so the response goes out first (see
    # routers/health_reports.py). Kept inline when no scheduler is supplied,
    # so direct service-level callers and the test suite behave as before.
    # Best-effort either way: a detection failure must never prevent a
    # farmer's report from being saved.
    _run_surveillance(report["location_id"], schedule)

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

    - Whoever filed the report (the reporting farmer) can always view their
      own submission.
    - A veterinarian can view it only once assistance has been requested
      (status != 'NEW'), and only if it's unclaimed or claimed by them —
      a case another vet has already claimed is not "their" data.
    Anyone else (OFFICIAL — not in scope this phase) is denied.
    """
    if viewer_role == "FARMER":
        return report_row["reporter_id"] == viewer_user_id
    if viewer_role == "VETERINARIAN":
        if report_row["status"] == "NEW":
            return False
        assigned = report_row.get("assigned_vet_id")
        return assigned is None or assigned == viewer_user_id
    if viewer_role == "PARA_VET":
        # MAJOR PHASE 1: a para-vet provides broad field support once
        # assistance has been requested — unlike a veterinarian, they never
        # "claim" a case (no assigned_vet_id concept applies to them), so
        # visibility is simply "not still NEW", the same floor a vet's
        # unclaimed-case visibility already uses. They can never see a case
        # nobody has asked for help with yet.
        return report_row["status"] != "NEW"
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
    """PHASE 1 fix (item 2): this used to call profile_service.get_profile()
    once per case-update row just to resolve `updated_by_role` -- a genuine
    N+1 (a report with a long history of claim/status/field-visit updates
    meant one query per row). Batched into a single `.in_()` lookup."""
    supabase = get_supabase_admin()
    result = (
        supabase.table("case_updates")
        .select("id,status,notes,created_at,updated_by")
        .eq("report_id", report_id)
        .order("created_at", desc=False)
        .execute()
    )
    rows = result.data or []
    updater_ids = list({row["updated_by"] for row in rows if row.get("updated_by")})
    roles_by_id: dict = {}
    if updater_ids:
        profile_rows = supabase.table("profiles").select("id,role").in_("id", updater_ids).execute().data or []
        roles_by_id = {row["id"]: row["role"] for row in profile_rows}
    return [
        CaseUpdateOut(
            id=row["id"],
            status=row["status"],
            notes=row.get("notes"),
            updated_by_role=roles_by_id.get(row.get("updated_by")),
            created_at=row["created_at"],
        )
        for row in rows
    ]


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
    is_reporter = viewer_role == "FARMER" and viewer_user_id == report_row["reporter_id"]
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
    # The stored level/score below are authoritative; this recompute exists
    # only to regenerate the plain-language REASONS for display.
    #
    # It must therefore be given the SAME inputs the original evaluation had.
    # It previously omitted `herd_size` and `symptom_duration_days`, so the
    # reasons a farmer or vet read were derived from a different, smaller
    # input than the level shown beside them — a report that reached HIGH
    # because most of a herd was affected displayed that level with the
    # proportion reason silently missing from the explanation. The animal and
    # herd rows are already loaded above, so the denominator costs nothing.
    if herd is not None:
        group_size = herd.total_count
    elif animal is not None or report_row.get("animal_id"):
        group_size = 1
    else:
        group_size = None

    started_at = report_row.get("symptoms_started_at")
    if isinstance(started_at, str):
        started_at = surveillance_engine.parse_timestamp(started_at)

    triage_input = TriageInput(
        affected_count=report_row["affected_count"],
        death_count=report_row["death_count"],
        symptoms=symptom_inputs,
        condition_trend=report_row.get("condition_trend"),
        herd_size=group_size,
        symptom_duration_days=_symptom_duration_days(started_at),
    )
    recomputed = evaluate_triage(triage_input)
    triage = TriageResult(
        triage_level=report_row["triage_level"] or recomputed.triage_level,
        risk_score=float(report_row["risk_score"] if report_row["risk_score"] is not None else recomputed.risk_score),
        reasons=recomputed.reasons,
        guidance=guidance_for(report_row["triage_level"] or recomputed.triage_level),
    )

    # MAJOR PHASE 1: local imports to avoid a circular import — both
    # diagnostic_service and escalation_service import THIS module (to
    # reuse get_report_row/get_report_detail for their own authorization),
    # so they can't be imported at module level here.
    from app.services import diagnostic_service, escalation_service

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
        diagnostic_referrals=diagnostic_service.list_referrals_for_report(report_row["id"]),
        escalations=escalation_service.list_escalations_for_report(report_row["id"]),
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

        # Req #14: targeted routing, not a nationwide broadcast — notify
        # only the vets/para-vets whose configured service area covers this
        # report's district (falling back to "everyone with that role" when
        # the district is unscoped/uncovered; see
        # geo_service.recipients_covering_district). Best-effort, same
        # non-blocking pattern as surveillance_engine's call below.
        try:
            district = geo_service.district_for_location(row["location_id"])
            if district:
                recipients = geo_service.recipients_covering_district(
                    "VETERINARIAN", district
                ) + geo_service.recipients_covering_district("PARA_VET", district)
                notification_service.create_for_many(
                    recipients,
                    "CASE_UPDATE",
                    "Veterinary assistance requested",
                    f"A farmer in {district} has requested veterinary assistance for a health report.",
                    related_report_id=report_id,
                    # FINAL REMAINING FIXES pass (issue #3): `district` is a
                    # place name from this project's own location data, not
                    # user-typed free text -- safe to interpolate.
                    title_key="notifications.messages.assistanceRequested.title",
                    message_key="notifications.messages.assistanceRequested.message",
                    params={"district": district},
                )
        except Exception:  # noqa: BLE001 - notifications are best-effort, see notification_service docstring
            logger.warning("Failed to notify vets/para-vets for report %s", report_id, exc_info=True)
    # else: already requested (or further along) — idempotent no-op, just
    # return the current state rather than erroring on a repeat click.

    return build_report_detail(row, viewer_role="FARMER", viewer_user_id=farmer_id)


def add_field_visit_note(
    report_id: str,
    para_vet_id: str,
    notes: str,
    *,
    vaccination_given: bool = False,
    vaccine_name: Optional[str] = None,
    vaccination_date=None,
    vaccination_notes: Optional[str] = None,
    first_aid_given: bool = False,
    first_aid_details: Optional[str] = None,
    first_aid_date=None,
    other_treatment_given: bool = False,
    other_treatment_details: Optional[str] = None,
    other_treatment_date=None,
) -> HealthReportDetail:
    """MAJOR PHASE 1: a para-vet's field observation/follow-up note on a
    case they're authorized to view (see _can_view's PARA_VET branch).
    Recorded as a case_updates row with status FIELD_VISIT — a value
    case_updates_status_check already allowed (distinct from the four
    health_reports.status values) — so this never touches the report's own
    status, only its audit trail. A para-vet cannot claim a case or move it
    to INVESTIGATING/RESOLVED; that stays exclusively a veterinarian action
    (see vet_case_service.claim_case/update_status).

    FINAL BUG-FIX pass, req #12/#13: when a vaccination and/or first-aid
    intervention was given, a real vaccination_records/treatment_records row
    is written too (via care_service — the same tables a veterinarian's own
    care records use), so it appears in the animal/herd's unified health
    history exactly like any other intervention, with the responsible
    para-vet, the date, and notes preserved. This is never a diagnosis --
    only "what was done" is recorded. Nothing is written if the report isn't
    linked to a specific animal or herd (care records require exactly one of
    animal_id/herd_id) -- the free-text field-visit note still captures it
    in that case."""
    row = get_report_row(report_id)
    if row is None or not _can_view(row, "PARA_VET", para_vet_id):
        raise HealthReportError(404, "Health report not found.")

    supabase = get_supabase_admin()
    supabase.table("case_updates").insert(
        {"report_id": report_id, "updated_by": para_vet_id, "status": "FIELD_VISIT", "notes": notes}
    ).execute()

    # Local import to avoid a circular import: care_service imports this
    # module (to reuse get_report_detail for treatment/report linkage), so
    # it can't be imported at module level here — same pattern already used
    # below for diagnostic_service/escalation_service.
    from app.services import care_service
    from app.models.care import TreatmentCreate, VaccinationCreate

    animal_id = row.get("animal_id")
    herd_id = row.get("herd_id")
    if animal_id or herd_id:
        if vaccination_given:
            try:
                care_service.create_vaccination(
                    para_vet_id,
                    VaccinationCreate(
                        animal_id=animal_id,
                        herd_id=herd_id,
                        vaccine_name=vaccine_name or "Vaccination (field visit)",
                        vaccination_date=vaccination_date or datetime.now().date(),
                        notes=vaccination_notes or notes,
                    ),
                )
            except Exception:  # noqa: BLE001 - the field-visit note itself must still succeed
                logger.warning("Failed to record vaccination from field visit for report %s", report_id, exc_info=True)
        if first_aid_given:
            try:
                care_service.create_treatment(
                    para_vet_id,
                    "PARA_VET",
                    TreatmentCreate(
                        animal_id=animal_id,
                        herd_id=herd_id,
                        related_report_id=report_id,
                        treatment_date=first_aid_date or datetime.now().date(),
                        treatment_description=first_aid_details or "First aid given (field visit)",
                        notes=notes,
                    ),
                )
            except Exception:  # noqa: BLE001 - the field-visit note itself must still succeed
                logger.warning("Failed to record first aid from field visit for report %s", report_id, exc_info=True)
        # PHASE 1 (item 9): a third, independent structured category --
        # "other treatment/intervention" -- alongside vaccination and
        # first-aid/bandaging-dressing above. Recorded as its own
        # treatment_records row (a report can have more than one), same
        # best-effort/never-block-the-note handling as the other two.
        if other_treatment_given:
            try:
                care_service.create_treatment(
                    para_vet_id,
                    "PARA_VET",
                    TreatmentCreate(
                        animal_id=animal_id,
                        herd_id=herd_id,
                        related_report_id=report_id,
                        treatment_date=other_treatment_date or datetime.now().date(),
                        treatment_description=other_treatment_details or "Other treatment given (field visit)",
                        notes=notes,
                    ),
                )
            except Exception:  # noqa: BLE001 - the field-visit note itself must still succeed
                logger.warning(
                    "Failed to record other treatment from field visit for report %s", report_id, exc_info=True
                )

    # Req #14: the reporting farmer, and the vet actually handling this case
    # (if any), both count as "meaningful changes/follow-up" recipients —
    # best-effort, non-blocking, same pattern used throughout this module.
    try:
        para_vet_name = profile_service.get_profile(para_vet_id)
        actor = para_vet_name.full_name if para_vet_name else "A para-veterinary worker"
        notification_service.create(
            row["reporter_id"],
            "CASE_UPDATE",
            "Field visit recorded on your report",
            f"{actor} added a field visit note to your report.",
            related_report_id=report_id,
            # FINAL REMAINING FIXES pass (issue #3): `actor` is a name
            # resolved from this project's own profile data, not free text
            # someone typed -- safe to interpolate into a translated
            # template, same as `district` above.
            title_key="notifications.messages.fieldVisitRecordedForReporter.title",
            message_key="notifications.messages.fieldVisitRecordedForReporter.message",
            params={"actor": actor},
        )
        if row.get("assigned_vet_id"):
            notification_service.create(
                row["assigned_vet_id"],
                "CASE_UPDATE",
                "Field visit note added",
                f"{actor} added a field visit note to a case you're handling.",
                related_report_id=report_id,
                title_key="notifications.messages.fieldVisitRecordedForVet.title",
                message_key="notifications.messages.fieldVisitRecordedForVet.message",
                params={"actor": actor},
            )
    except Exception:  # noqa: BLE001 - notifications are best-effort, see notification_service docstring
        logger.warning("Failed to notify on field visit note for report %s", report_id, exc_info=True)

    return build_report_detail(row, viewer_role="PARA_VET", viewer_user_id=para_vet_id)
