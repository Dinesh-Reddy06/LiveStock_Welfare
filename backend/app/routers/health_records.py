"""
MAJOR PHASE 1: vaccination/treatment records (sections C & D) and the
unified animal/herd health-history timeline (section B).

Write access (recording a vaccination/treatment) is VETERINARIAN/PARA_VET
only, enforced by require_role. Read access varies by caller — a farmer
sees only their own animals'/herds' records, a vet/para-vet may look up any
animal/herd (professional context) — so those endpoints use `require_profile`
(any authenticated profile) and delegate the actual per-role decision to the
service layer (care_service / history_service), which is where it's actually
enforced regardless of how a request reaches it.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.dependencies import AuthenticatedUser, require_profile, require_role
from app.models.care import TreatmentCreate, TreatmentOut, VaccinationCreate, VaccinationOut
from app.models.history import AnimalHistory, HerdHistory
from app.services import care_service, history_service
from app.services.animal_service import AnimalNotFoundError
from app.services.care_service import CareRecordError
from app.services.herd_service import HerdNotFoundError

router = APIRouter(tags=["health-records"])

_CARE_WRITE_ROLES = ("VETERINARIAN", "PARA_VET")


@router.post("/vaccinations", response_model=VaccinationOut, status_code=status.HTTP_201_CREATED)
async def create_vaccination(
    payload: VaccinationCreate, current: AuthenticatedUser = Depends(require_role(*_CARE_WRITE_ROLES))
) -> VaccinationOut:
    try:
        return care_service.create_vaccination(current.user_id, payload)
    except CareRecordError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/treatments", response_model=TreatmentOut, status_code=status.HTTP_201_CREATED)
async def create_treatment(
    payload: TreatmentCreate, current: AuthenticatedUser = Depends(require_role(*_CARE_WRITE_ROLES))
) -> TreatmentOut:
    try:
        return care_service.create_treatment(current.user_id, current.profile.role, payload)
    except CareRecordError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/animals/{animal_id}/vaccinations", response_model=List[VaccinationOut])
async def list_animal_vaccinations(
    animal_id: str, current: AuthenticatedUser = Depends(require_profile)
) -> List[VaccinationOut]:
    try:
        return care_service.list_vaccinations_for_animal(current.profile.role, current.user_id, animal_id)
    except AnimalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Animal not found") from exc


@router.get("/herds/{herd_id}/vaccinations", response_model=List[VaccinationOut])
async def list_herd_vaccinations(
    herd_id: str, current: AuthenticatedUser = Depends(require_profile)
) -> List[VaccinationOut]:
    try:
        return care_service.list_vaccinations_for_herd(current.profile.role, current.user_id, herd_id)
    except HerdNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Herd not found") from exc


@router.get("/animals/{animal_id}/treatments", response_model=List[TreatmentOut])
async def list_animal_treatments(
    animal_id: str, current: AuthenticatedUser = Depends(require_profile)
) -> List[TreatmentOut]:
    try:
        return care_service.list_treatments_for_animal(current.profile.role, current.user_id, animal_id)
    except AnimalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Animal not found") from exc


@router.get("/herds/{herd_id}/treatments", response_model=List[TreatmentOut])
async def list_herd_treatments(
    herd_id: str, current: AuthenticatedUser = Depends(require_profile)
) -> List[TreatmentOut]:
    try:
        return care_service.list_treatments_for_herd(current.profile.role, current.user_id, herd_id)
    except HerdNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Herd not found") from exc


@router.get("/animals/{animal_id}/history", response_model=AnimalHistory)
async def get_animal_history(
    animal_id: str, current: AuthenticatedUser = Depends(require_profile)
) -> AnimalHistory:
    try:
        return history_service.get_animal_history(current.profile.role, current.user_id, animal_id)
    except AnimalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Animal not found") from exc


@router.get("/herds/{herd_id}/history", response_model=HerdHistory)
async def get_herd_history(herd_id: str, current: AuthenticatedUser = Depends(require_profile)) -> HerdHistory:
    try:
        return history_service.get_herd_history(current.profile.role, current.user_id, herd_id)
    except HerdNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Herd not found") from exc
