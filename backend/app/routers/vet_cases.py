from typing import List

from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AuthenticatedUser, require_role
from app.models.health_report import CaseStatusUpdate, HealthReportDetail, VetCaseListItem
from app.services import vet_case_service
from app.services.vet_case_service import VetCaseError

router = APIRouter(prefix="/vet/cases", tags=["vet-cases"])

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
