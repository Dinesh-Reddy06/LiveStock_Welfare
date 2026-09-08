from typing import List

from fastapi import APIRouter, Depends

from app.auth.dependencies import get_current_user
from app.models.reference import AdminAreaOut, SymptomOut
from app.services import reference_service

router = APIRouter(prefix="/reference", tags=["reference"])


@router.get("/symptoms", response_model=List[SymptomOut])
def get_symptoms(_current=Depends(get_current_user)) -> List[SymptomOut]:
    return reference_service.list_symptoms()


@router.get("/admin-areas", response_model=List[AdminAreaOut])
def get_admin_areas() -> List[AdminAreaOut]:
    """India's States/UTs and their districts — the vocabulary the address
    dropdowns are built from.

    Deliberately UNAUTHENTICATED: it is static data shipped in this
    repository (app/data/india_admin.json), identical for every caller, and
    the signup form needs it before an account exists. Requiring a token
    here would mean a farmer could not pick their district while registering.
    Contains no user data — see reference_service.list_admin_areas on why
    this does not reintroduce the directory endpoints removed below.
    """
    return reference_service.list_admin_areas()


# FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026): `GET /reference/locations`
# and `GET /reference/districts` were removed from here. Both let ANY
# authenticated user (any role) pull a system-wide directory — every saved
# address (village/block/district/state across every profile, animal, herd,
# and report) or every known district — which is exactly the "selectable
# global directory" Requirements Lock V2 section 19 forbids, independent of
# whether any frontend screen still called it. `reference_service.list_locations()`
# and `geo_service.list_districts()` themselves are kept as internal, non-HTTP
# reference-data reads (the latter is still used by geo_service's own
# district-validation logic) — only the public HTTP endpoints exposing them
# as a browsable directory are gone.
