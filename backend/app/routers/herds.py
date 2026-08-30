from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.dependencies import AuthenticatedUser, require_role
from app.models.herd import HerdCreate, HerdOut, HerdUpdate
from app.services import herd_service
from app.services.herd_service import HerdNotFoundError

router = APIRouter(prefix="/herds", tags=["herds"])

_OWNER_ROLE = ("FARMER",)


@router.get("", response_model=list[HerdOut])
async def list_my_herds(
    current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE)),
) -> list[HerdOut]:
    return herd_service.list_herds(current.user_id)


@router.post("", response_model=HerdOut, status_code=status.HTTP_201_CREATED)
async def create_herd(
    payload: HerdCreate, current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE))
) -> HerdOut:
    return herd_service.create_herd(current.user_id, payload)


@router.get("/{herd_id}", response_model=HerdOut)
async def get_herd(
    herd_id: str, current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE))
) -> HerdOut:
    try:
        return herd_service.get_herd(current.user_id, herd_id)
    except HerdNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Herd not found") from exc


@router.put("/{herd_id}", response_model=HerdOut)
async def update_herd(
    herd_id: str,
    payload: HerdUpdate,
    current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE)),
) -> HerdOut:
    try:
        return herd_service.update_herd(current.user_id, herd_id, payload)
    except HerdNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Herd not found") from exc


@router.delete("/{herd_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_herd(
    herd_id: str, current: AuthenticatedUser = Depends(require_role(*_OWNER_ROLE))
) -> None:
    try:
        herd_service.delete_herd(current.user_id, herd_id)
    except HerdNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Herd not found") from exc
