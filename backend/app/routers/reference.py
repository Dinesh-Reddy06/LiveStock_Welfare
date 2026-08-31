from typing import List

from fastapi import APIRouter, Depends

from app.auth.dependencies import get_current_user
from app.models.reference import LocationOut, SymptomOut
from app.services import geo_service, reference_service

router = APIRouter(prefix="/reference", tags=["reference"])


@router.get("/symptoms", response_model=List[SymptomOut])
async def get_symptoms(_current=Depends(get_current_user)) -> List[SymptomOut]:
    return reference_service.list_symptoms()


@router.get("/locations", response_model=List[LocationOut])
async def get_locations(_current=Depends(get_current_user)) -> List[LocationOut]:
    return reference_service.list_locations()


@router.get("/districts", response_model=List[str])
async def get_districts(_current=Depends(get_current_user)) -> List[str]:
    """Every district currently known to the system (derived from
    `locations`) — used to populate the Vet service-area / Official
    jurisdiction picker (see Phase 6: Smart Geographic Routing)."""
    return geo_service.list_districts()
