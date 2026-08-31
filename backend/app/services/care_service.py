"""
Data-access layer for `vaccination_records` and `treatment_records`
(MAJOR PHASE 1, sections C & D).

Write access: VETERINARIAN and PARA_VET only (enforced by the router's
require_role, and re-checked implicitly here — see module docstring on
animal_service.get_animal_for_viewer). Recording a routine vaccination or a
basic field treatment is proactive field work, not necessarily tied to an
existing health report/case — so writes only require the animal/herd to
actually exist, not that the caller already has an open case for it. This
mirrors how a real field vet/para-vet works (they vaccinate healthy animals
on rounds, not only animals with an active complaint).

Read access reuses animal_service.get_animal_for_viewer / herd_service's
matching function: a farmer sees only their own animals'/herds' records; a
vet or para-vet may look up any animal/herd's care history (the same
"professional context" access already established there); an official gets
nothing (aggregate surveillance only).
"""
from typing import List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.care import TreatmentCreate, TreatmentOut, VaccinationCreate, VaccinationOut
from app.services import animal_service, herd_service, health_report_service, profile_service


class CareRecordError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _confirm_animal_or_herd_exists(animal_id: Optional[str], herd_id: Optional[str]) -> None:
    if animal_id and not animal_service.animal_exists(animal_id):
        raise CareRecordError(404, "Animal not found.")
    if herd_id and not herd_service.herd_exists(herd_id):
        raise CareRecordError(404, "Herd not found.")


def _display_name(profile_id: Optional[str]) -> Optional[str]:
    if not profile_id:
        return None
    profile = profile_service.get_profile(profile_id)
    return profile.full_name if profile else None


def _to_vaccination_out(row: dict) -> VaccinationOut:
    return VaccinationOut(
        id=row["id"],
        animal_id=row.get("animal_id"),
        herd_id=row.get("herd_id"),
        vaccine_name=row["vaccine_name"],
        vaccination_date=row["vaccination_date"],
        next_due_date=row.get("next_due_date"),
        administered_by=row.get("administered_by"),
        administered_by_name=_display_name(row.get("administered_by")),
        notes=row.get("notes"),
        created_at=row.get("created_at"),
    )


def _to_treatment_out(row: dict) -> TreatmentOut:
    return TreatmentOut(
        id=row["id"],
        animal_id=row.get("animal_id"),
        herd_id=row.get("herd_id"),
        related_report_id=row.get("related_report_id"),
        treatment_date=row["treatment_date"],
        treatment_description=row["treatment_description"],
        provided_by=row.get("provided_by"),
        provided_by_name=_display_name(row.get("provided_by")),
        notes=row.get("notes"),
        created_at=row.get("created_at"),
    )


# -- vaccinations -------------------------------------------------------


def create_vaccination(recorder_id: str, payload: VaccinationCreate) -> VaccinationOut:
    _confirm_animal_or_herd_exists(payload.animal_id, payload.herd_id)
    supabase = get_supabase_admin()
    row = {
        "animal_id": payload.animal_id,
        "herd_id": payload.herd_id,
        "vaccine_name": payload.vaccine_name,
        "vaccination_date": payload.vaccination_date.isoformat(),
        "next_due_date": payload.next_due_date.isoformat() if payload.next_due_date else None,
        "administered_by": recorder_id,
        "notes": payload.notes,
    }
    result = supabase.table("vaccination_records").insert(row).execute()
    if not result.data:
        raise CareRecordError(500, "Failed to record vaccination.")
    return _to_vaccination_out(result.data[0])


def list_vaccinations_for_animal(viewer_role: str, viewer_id: str, animal_id: str) -> List[VaccinationOut]:
    animal_service.get_animal_for_viewer(viewer_role, viewer_id, animal_id)  # raises if not authorized
    return _list_vaccinations(animal_id=animal_id)


def list_vaccinations_for_herd(viewer_role: str, viewer_id: str, herd_id: str) -> List[VaccinationOut]:
    herd_service.get_herd_for_viewer(viewer_role, viewer_id, herd_id)
    return _list_vaccinations(herd_id=herd_id)


def _list_vaccinations(animal_id: Optional[str] = None, herd_id: Optional[str] = None) -> List[VaccinationOut]:
    supabase = get_supabase_admin()
    query = supabase.table("vaccination_records").select("*")
    query = query.eq("animal_id", animal_id) if animal_id else query.eq("herd_id", herd_id)
    rows = query.order("vaccination_date", desc=True).execute().data or []
    return [_to_vaccination_out(r) for r in rows]


# -- treatments -----------------------------------------------------------


def create_treatment(recorder_id: str, recorder_role: str, payload: TreatmentCreate) -> TreatmentOut:
    _confirm_animal_or_herd_exists(payload.animal_id, payload.herd_id)
    if payload.related_report_id:
        # Reuses the exact same case-viewability rule a vet/para-vet already
        # needs to view the case at all — linking a treatment to a report
        # the recorder isn't authorized to see would leak its existence.
        try:
            health_report_service.get_report_detail(
                payload.related_report_id, viewer_role=recorder_role, viewer_user_id=recorder_id
            )
        except health_report_service.HealthReportError as exc:
            raise CareRecordError(exc.status_code, "Related health report not found.") from exc

    supabase = get_supabase_admin()
    row = {
        "animal_id": payload.animal_id,
        "herd_id": payload.herd_id,
        "related_report_id": payload.related_report_id,
        "treatment_date": payload.treatment_date.isoformat(),
        "treatment_description": payload.treatment_description,
        "provided_by": recorder_id,
        "notes": payload.notes,
    }
    result = supabase.table("treatment_records").insert(row).execute()
    if not result.data:
        raise CareRecordError(500, "Failed to record treatment.")
    return _to_treatment_out(result.data[0])


def list_treatments_for_animal(viewer_role: str, viewer_id: str, animal_id: str) -> List[TreatmentOut]:
    animal_service.get_animal_for_viewer(viewer_role, viewer_id, animal_id)
    return _list_treatments(animal_id=animal_id)


def list_treatments_for_herd(viewer_role: str, viewer_id: str, herd_id: str) -> List[TreatmentOut]:
    herd_service.get_herd_for_viewer(viewer_role, viewer_id, herd_id)
    return _list_treatments(herd_id=herd_id)


def _list_treatments(animal_id: Optional[str] = None, herd_id: Optional[str] = None) -> List[TreatmentOut]:
    supabase = get_supabase_admin()
    query = supabase.table("treatment_records").select("*")
    query = query.eq("animal_id", animal_id) if animal_id else query.eq("herd_id", herd_id)
    rows = query.order("treatment_date", desc=True).execute().data or []
    return [_to_treatment_out(r) for r in rows]
