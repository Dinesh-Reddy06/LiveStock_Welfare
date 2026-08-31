"""MAJOR PHASE 1, section E: diagnostic laboratories, veterinary
dispensaries, and hospitals/clinics — read-only reference data, open to any
authenticated profile (veterinarians are the primary users for diagnostic
referrals, but a farmer being shown nearby veterinary facilities is
harmless — nothing here is operational/sensitive, unlike a case or a
farmer's own records; see app/models/facility.py)."""
from typing import List, Optional

from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import AuthenticatedUser, get_current_user
from app.models.facility import FacilityOut
from app.services import facility_service

router = APIRouter(prefix="/facilities", tags=["facilities"])


@router.get("", response_model=List[FacilityOut])
async def list_facilities(
    district: Optional[str] = Query(default=None, description="Filter to facilities in this district"),
    _current: AuthenticatedUser = Depends(get_current_user),
) -> List[FacilityOut]:
    return facility_service.list_facilities(district=district)
