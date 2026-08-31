"""MAJOR PHASE 1, section E: diagnostic laboratories, veterinary
dispensaries, and hospitals/clinics — read-only reference data, open to any
authenticated profile (veterinarians are the primary users for diagnostic
referrals, but a farmer being shown nearby veterinary facilities is
harmless — nothing here is operational/sensitive, unlike a case or a
farmer's own records; see app/models/facility.py)."""
from typing import List, Optional

from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import AuthenticatedUser, get_current_user, require_role
from app.models.facility import FacilityCreate, FacilityOut
from app.services import facility_service

router = APIRouter(prefix="/facilities", tags=["facilities"])

# FINAL BUG-FIX pass, req #10: registration is deliberately open to every
# professional role that might need to point a case at a real diagnostic
# center — not a full admin/dashboard role. Farmers never register a
# facility (they have no case-management workflow that needs one).
_REGISTRATION_ROLES = ("VETERINARIAN", "PARA_VET", "OFFICIAL")


@router.get("", response_model=List[FacilityOut])
async def list_facilities(
    district: Optional[str] = Query(default=None, description="Filter to facilities in this district"),
    _current: AuthenticatedUser = Depends(get_current_user),
) -> List[FacilityOut]:
    return facility_service.list_facilities(district=district)


@router.post("", response_model=FacilityOut, status_code=201)
async def register_facility(
    payload: FacilityCreate, _current: AuthenticatedUser = Depends(require_role(*_REGISTRATION_ROLES))
) -> FacilityOut:
    """Register a new diagnostic center/lab (or dispensary/hospital/clinic)
    — see facility_service.create_facility's docstring."""
    return facility_service.create_facility(payload)
