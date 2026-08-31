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
from app.models.geo import DistrictAssignment
from app.models.health_report import FieldVisitNoteCreate, HealthReportDetail, VetCaseListItem
from app.services import geo_service, para_vet_service
from app.services.geo_service import GeoError
from app.services.health_report_service import HealthReportError

router = APIRouter(prefix="/para-vet/cases", tags=["para-vet"])

# Separate router (different path prefix, same role guard) for a para-vet's
# own district coverage — same pattern, and the same underlying
# `vet_service_areas` table/geo_service functions, as vet_cases.py's own
# service_areas_router. Kept as its own endpoint (rather than widening the
# veterinarian-only /vet/service-areas route to accept PARA_VET) so each
# role's routes stay under its own role guard and its own path, matching
# how /vet/cases and /para-vet/cases are already kept separate.
service_areas_router = APIRouter(prefix="/para-vet/service-areas", tags=["para-vet"])

_PARA_VET_ROLE = ("PARA_VET",)


@router.get("", response_model=List[VetCaseListItem])
async def list_cases(current: AuthenticatedUser = Depends(require_role(*_PARA_VET_ROLE))) -> List[VetCaseListItem]:
    """Every case that has had assistance requested (status != NEW) within
    this para-vet's configured districts, or every such case if they haven't
    configured any (see para_vet_service.list_cases)."""
    return para_vet_service.list_cases(current.user_id)


@router.post("/{report_id}/field-visit", response_model=HealthReportDetail)
async def add_field_visit_note(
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
        return para_vet_service.add_field_visit_note(report_id, current.user_id, payload.notes)
    except HealthReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@service_areas_router.get("", response_model=DistrictAssignment)
async def get_my_service_areas(current: AuthenticatedUser = Depends(require_role(*_PARA_VET_ROLE))) -> DistrictAssignment:
    """The districts this para-vet has chosen to cover. An empty list means
    "unscoped" — see para_vet_service.list_cases's fallback rules (same rule,
    same underlying table, as the veterinarian equivalent)."""
    return DistrictAssignment(districts=geo_service.get_vet_districts(current.user_id))


@service_areas_router.put("", response_model=DistrictAssignment)
async def set_my_service_areas(
    payload: DistrictAssignment, current: AuthenticatedUser = Depends(require_role(*_PARA_VET_ROLE))
) -> DistrictAssignment:
    """Replace-all: the full list of districts this para-vet now covers."""
    try:
        return DistrictAssignment(districts=geo_service.set_vet_districts(current.user_id, payload.districts))
    except GeoError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
