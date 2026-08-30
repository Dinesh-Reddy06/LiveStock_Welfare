from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.dependencies import AuthenticatedUser, require_role
from app.models.animal import AnimalCreate, AnimalOut, AnimalUpdate
from app.services import animal_service
from app.services.animal_service import AnimalNotFoundError

router = APIRouter(prefix="/animals", tags=["animals"])

# Scoped to farmers managing their own livestock (matches this phase's
# requirements). Not opened to FIELD_WORKER/VETERINARIAN/OFFICIAL — those
# roles view animals only through health-report/case context, not as an
# owner-editable list, so extending access is left for when that need
# actually shows up rather than guessed at now.
_OWNER_ROLE = ("FARMER",)


@router.get("", response_model=list[AnimalOut])
async def list_my_animals(
    current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE)),
) -> list[AnimalOut]:
    return animal_service.list_animals(current.user_id)


@router.post("", response_model=AnimalOut, status_code=status.HTTP_201_CREATED)
async def create_animal(
    payload: AnimalCreate, current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE))
) -> AnimalOut:
    return animal_service.create_animal(current.user_id, payload)


@router.get("/{animal_id}", response_model=AnimalOut)
async def get_animal(
    animal_id: str, current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE))
) -> AnimalOut:
    try:
        return animal_service.get_animal(current.user_id, animal_id)
    except AnimalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Animal not found") from exc


@router.put("/{animal_id}", response_model=AnimalOut)
async def update_animal(
    animal_id: str,
    payload: AnimalUpdate,
    current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE)),
) -> AnimalOut:
    try:
        return animal_service.update_animal(current.user_id, animal_id, payload)
    except AnimalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Animal not found") from exc


@router.delete("/{animal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_animal(
    animal_id: str, current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE))
) -> None:
    try:
        animal_service.delete_animal(current.user_id, animal_id)
    except AnimalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Animal not found") from exc
