from typing import List

from fastapi import APIRouter, Depends

from app.auth.dependencies import get_current_user
from app.models.reference import LocationOut, SymptomOut
from app.services import reference_service

router = APIRouter(prefix="/reference", tags=["reference"])


@router.get("/symptoms", response_model=List[SymptomOut])
async def get_symptoms(_current=Depends(get_current_user)) -> List[SymptomOut]:
    return reference_service.list_symptoms()


@router.get("/locations", response_model=List[LocationOut])
async def get_locations(_current=Depends(get_current_user)) -> List[LocationOut]:
    return reference_service.list_locations()
