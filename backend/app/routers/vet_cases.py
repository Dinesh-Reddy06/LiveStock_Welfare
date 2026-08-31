from typing import List

from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AuthenticatedUser, require_role
from app.models.diagnostics import DiagnosticReferralCreate, DiagnosticReferralOut, DiagnosticReferralStatusUpdate
from app.models.escalation import CaseEscalationCreate, CaseEscalationOut
from app.models.geo import DistrictAssignment
from app.models.health_report import CaseStatusUpdate, HealthReportDetail, VetCaseListItem
from app.services import diagnostic_service, escalation_service, geo_service, vet_case_service
from app.services.diagnostic_service import DiagnosticError
from app.services.escalation_service import EscalationError
from app.services.geo_service import GeoError
from app.services.vet_case_service import VetCaseError

router = APIRouter(prefix="/vet/cases", tags=["vet-cases"])

# Separate router (different path prefix, same role guard) for a vet's own
# service-area configuration — see geo_service.py. Kept in this file rather
# than a new one since it's the same "vet self-service" concern as the rest
# of this router.
service_areas_router = APIRouter(prefix="/vet/service-areas", tags=["vet-cases"])

_VET_ROLE = ("VETERINARIAN",)


@router.get("", response_model=List[VetCaseListItem])
async def list_cases(current: AuthenticatedUser = Depends(require_role(*_VET_ROLE))) -> List[VetCaseListItem]:
    """Cases available to this vet: every unclaimed assistance request, plus
    every case they have personally claimed (at any status, so resolved
    cases stay visible as history). Prioritized by triage severity."""
    return vet_case_service.list_cases(current.user_id)


@router.post("/{report_id}/claim", response_model=HealthReportDetail)
async def claim_case(
    report_id: str, current: AuthenticatedUser = Depends(require_role(*_VET_ROLE))
) -> HealthReportDetail:
    try:
        return vet_case_service.claim_case(report_id, current.user_id)
    except VetCaseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.put("/{report_id}/status", response_model=HealthReportDetail)
async def update_case_status(
    report_id: str,
    payload: CaseStatusUpdate,
    current: AuthenticatedUser = Depends(require_role(*_VET_ROLE)),
) -> HealthReportDetail:
    """Only the vet who claimed this specific case may update its status —
    enforced in vet_case_service.update_status (404 otherwise, not just a
    hidden UI button, per the "backend must enforce authorization" rule)."""
    try:
        return vet_case_service.update_status(report_id, current.user_id, payload)
    except VetCaseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/{report_id}/diagnostic-referrals", response_model=DiagnosticReferralOut, status_code=201)
async def request_diagnostic_referral(
    report_id: str,
    payload: DiagnosticReferralCreate,
    current: AuthenticatedUser = Depends(require_role(*_VET_ROLE)),
) -> DiagnosticReferralOut:
    """MAJOR PHASE 1, section F. Only the vet who has actually claimed this
    case may request testing — see diagnostic_service's own docstring for
    why this mirrors update_case_status's ownership rule exactly."""
    try:
        return diagnostic_service.request_referral(report_id, current.user_id, payload)
    except DiagnosticError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.put("/{report_id}/diagnostic-referrals/{referral_id}/status", response_model=DiagnosticReferralOut)
async def update_diagnostic_referral_status(
    report_id: str,
    referral_id: str,
    payload: DiagnosticReferralStatusUpdate,
    current: AuthenticatedUser = Depends(require_role(*_VET_ROLE)),
) -> DiagnosticReferralOut:
    """Moves a referral forward one lifecycle step: SAMPLE_COLLECTED -> SENT
    -> RESULT_AVAILABLE. Only forward transitions are accepted (see
    DiagnosticReferralStatusUpdate's Literal)."""
    try:
        return diagnostic_service.update_referral_status(report_id, referral_id, current.user_id, payload)
    except DiagnosticError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/{report_id}/escalate", response_model=CaseEscalationOut, status_code=201)
async def escalate_case(
    report_id: str,
    payload: CaseEscalationCreate,
    current: AuthenticatedUser = Depends(require_role(*_VET_ROLE)),
) -> CaseEscalationOut:
    """MAJOR PHASE 1, section G. A serious-case decision, so this is
    veterinarian-only (never reachable by a para-vet) and, like diagnostic
    referrals, requires the calling vet to have actually claimed this case.
    Never auto-creates a surveillance alert — see escalation_service's
    docstring."""
    try:
        return escalation_service.create_escalation(report_id, current.user_id, payload)
    except EscalationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@service_areas_router.get("", response_model=DistrictAssignment)
async def get_my_service_areas(current: AuthenticatedUser = Depends(require_role(*_VET_ROLE))) -> DistrictAssignment:
    """The districts this vet has chosen to cover. An empty list means
    "unscoped" — see vet_case_service.list_cases's fallback rules."""
    return DistrictAssignment(districts=geo_service.get_vet_districts(current.user_id))


@service_areas_router.put("", response_model=DistrictAssignment)
async def set_my_service_areas(
    payload: DistrictAssignment, current: AuthenticatedUser = Depends(require_role(*_VET_ROLE))
) -> DistrictAssignment:
    """Replace-all: the full list of districts this vet now covers."""
    try:
        return DistrictAssignment(districts=geo_service.set_vet_districts(current.user_id, payload.districts))
    except GeoError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
