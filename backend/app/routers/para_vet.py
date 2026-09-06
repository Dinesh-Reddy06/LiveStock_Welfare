"""MAJOR PHASE 1, section A: para-veterinary worker case support queue.

A para-vet's case DETAIL view reuses the existing
`GET /health-reports/{report_id}` endpoint as-is — that route is already
open to any authenticated profile and delegates the actual "can this viewer
see this case" decision to health_report_service._can_view, which now has a
PARA_VET branch (see that module). No separate detail endpoint was needed
here — only the list and the one write action (field-visit notes) a para-vet
actually has that a farmer/vet doesn't."""
from typing import List

from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AuthenticatedUser, require_role
from app.models.health_report import FieldVisitNoteCreate, HealthReportDetail, VetCaseListItem
from app.services import para_vet_service
from app.services.health_report_service import HealthReportError

router = APIRouter(prefix="/para-vet/cases", tags=["para-vet"])

_PARA_VET_ROLE = ("PARA_VET",)


@router.get("", response_model=List[VetCaseListItem])
def list_cases(current: AuthenticatedUser = Depends(require_role(*_PARA_VET_ROLE))) -> List[VetCaseListItem]:
    """Every case that has had assistance requested (status != NEW) within
    this para-vet's configured districts, or every such case if they haven't
    configured any (see para_vet_service.list_cases)."""
    return para_vet_service.list_cases(current.user_id)


@router.post("/{report_id}/field-visit", response_model=HealthReportDetail)
def add_field_visit_note(
    report_id: str,
    payload: FieldVisitNoteCreate,
    current: AuthenticatedUser = Depends(require_role(*_PARA_VET_ROLE)),
) -> HealthReportDetail:
    """Record a field observation/follow-up note. Never changes the case's
    own status or claims it — see health_report_service.add_field_visit_note.
    Serious case decisions (claiming, resolving, requesting diagnostics,
    escalating) remain veterinarian-only actions, unreachable from this
    router by construction."""
    try:
        return para_vet_service.add_field_visit_note(report_id, current.user_id, payload)
    except HealthReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

# PHASE 1 (item 3): the old GET/PUT /para-vet/service-areas endpoints were
# removed here — same reasoning as vet_cases.py's service_areas_router.
# Registered once at signup, display-only via GET /profiles/me thereafter.
