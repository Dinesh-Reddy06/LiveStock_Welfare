from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.dependencies import AuthenticatedUser, get_current_user, require_profile
from app.models.profile import Profile, ProfileCreate, ProfileUpdate
from app.models.weather import WeatherContext
from app.services import profile_service, weather_service

router = APIRouter(prefix="/profiles", tags=["profiles"])

_NO_SAVED_LOCATION_MESSAGE = "Set a saved location on your profile to see local weather here."


@router.get("/me", response_model=Profile)
async def read_my_profile(current: AuthenticatedUser = Depends(get_current_user)) -> Profile:
    if current.profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found. Call POST /profiles/me to create one.",
        )
    return current.profile


@router.post("/me", response_model=Profile, status_code=status.HTTP_201_CREATED)
async def create_my_profile(
    payload: ProfileCreate, current: AuthenticatedUser = Depends(get_current_user)
) -> Profile:
    # Idempotent by design: if the frontend retries after a partial failure
    # (see FinishSetupPage.tsx), this must not error just because a profile
    # already exists.
    if current.profile is not None:
        return current.profile
    try:
        return profile_service.create_profile(current.user_id, payload)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Profile creation failed: {exc}",
        ) from exc


@router.put("/me", response_model=Profile)
async def update_my_profile(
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
    return weather_service.get_weather_context(location_id)
