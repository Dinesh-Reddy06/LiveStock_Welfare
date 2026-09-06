from typing import List

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.auth.dependencies import AuthenticatedUser, get_current_user, require_profile
from app.models.profile import Profile, ProfileCreate, ProfileUpdate
from app.models.verification import VerificationDocumentOut
from app.models.weather import WeatherContext
from app.services import profile_service, verification_service, weather_service

router = APIRouter(prefix="/profiles", tags=["profiles"])

_NO_SAVED_LOCATION_MESSAGE = "Set a saved location on your profile to see local weather here."


@router.get("/me", response_model=Profile)
def read_my_profile(current: AuthenticatedUser = Depends(get_current_user)) -> Profile:
    if current.profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found. Call POST /profiles/me to create one.",
        )
    return current.profile


@router.post("/me", response_model=Profile, status_code=status.HTTP_201_CREATED)
def create_my_profile(
    payload: ProfileCreate, current: AuthenticatedUser = Depends(get_current_user)
) -> Profile:
    # Idempotent by design: if the frontend retries after a partial failure
    # (see FinishSetupPage.tsx), this must not error just because a profile
    # already exists.
    if current.profile is not None:
        return current.profile
    try:
        # PHASE 2 (2026): `current.email` is the caller's own, already-
        # verified Supabase Auth email (get_current_user resolved it from
        # the bearer token itself, never from anything the client sent in
        # this payload) -- see profile_service.create_profile's docstring
        # for why it's denormalized onto the row.
        return profile_service.create_profile(current.user_id, payload, current.email)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Profile creation failed: {exc}",
        ) from exc


@router.put("/me", response_model=Profile)
def update_my_profile(
    payload: ProfileUpdate, current: AuthenticatedUser = Depends(require_profile)
) -> Profile:
    # `require_profile` guarantees `current.profile` exists, so this always
    # updates a real row rather than needing create-or-update branching.
    try:
        return profile_service.update_profile(current.user_id, payload)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Profile update failed: {exc}",
        ) from exc


@router.get("/me/weather", response_model=WeatherContext)
async def read_my_weather(current: AuthenticatedUser = Depends(require_profile)) -> WeatherContext:
    """Weather for the caller's own saved/default location — powers the
    Farmer Dashboard's weather card. Self-service by construction: this
    only ever resolves the CALLER's own `profile.location_id`, so
    `require_profile` (any authenticated profile) is the whole
    authorization check — no new access-control logic, and it reuses the
    same weather_service/cache as the report- and alert-level weather
    endpoints rather than a separate integration."""
    location_id = current.profile.location_id
    if not location_id:
        return WeatherContext(
            location_id="", weather=None, advisories=[], unavailable_reason=_NO_SAVED_LOCATION_MESSAGE
        )
    return await weather_service.get_weather_context_async(location_id)


# ---------------------------------------------------------------------
# PHASE 2 (2026), items 2/3: verification document upload for the caller's
# OWN, already-created application. `profile_id` is always current.user_id
# here -- never taken from the request -- so there is no way to attach a
# document to (or read a document list for) anyone else's application; a
# normal (including a PENDING) user still has no endpoint anywhere that
# returns document CONTENT -- only the ADMIN-only
# GET /admin/applications/{id}/documents/{id} does (item 3: "not returned
# by normal APIs").
# ---------------------------------------------------------------------


@router.post("/me/documents", response_model=VerificationDocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_my_verification_document(
    document_type: str = Form(...),
    file: UploadFile = File(...),
    current: AuthenticatedUser = Depends(require_profile),
) -> VerificationDocumentOut:
    content = await file.read()
    try:
        return verification_service.upload_document(
            profile_id=current.user_id,
            document_type=document_type,
            filename=file.filename or "upload",
            content_type=file.content_type or "application/octet-stream",
            file_bytes=content,
        )
    except verification_service.VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/me/documents", response_model=List[VerificationDocumentOut])
def list_my_verification_documents(
    current: AuthenticatedUser = Depends(require_profile),
) -> List[VerificationDocumentOut]:
    return verification_service.list_documents(current.user_id)
