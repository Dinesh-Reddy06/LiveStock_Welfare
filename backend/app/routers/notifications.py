"""Req #14: in-app notifications — self-service inbox for the caller's own
notifications only. There is no endpoint to read or manage anyone else's
notifications; every function here is scoped to `current.user_id`."""
from typing import List

from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AuthenticatedUser, require_profile
from app.models.notification import NotificationOut, UnreadCount
from app.services import notification_service
from app.services.notification_service import NotificationError

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/me", response_model=List[NotificationOut])
async def list_my_notifications(
    current: AuthenticatedUser = Depends(require_profile),
) -> List[NotificationOut]:
    return notification_service.list_for_user(current.user_id)


@router.get("/me/unread-count", response_model=UnreadCount)
async def get_unread_count(current: AuthenticatedUser = Depends(require_profile)) -> UnreadCount:
    return UnreadCount(unread_count=notification_service.unread_count(current.user_id))


@router.put("/{notification_id}/read", response_model=NotificationOut)
async def mark_notification_read(
    notification_id: str, current: AuthenticatedUser = Depends(require_profile)
) -> NotificationOut:
    try:
        return notification_service.mark_read(current.user_id, notification_id)
    except NotificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.put("/read-all", response_model=UnreadCount)
async def mark_all_notifications_read(current: AuthenticatedUser = Depends(require_profile)) -> UnreadCount:
    notification_service.mark_all_read(current.user_id)
    return UnreadCount(unread_count=0)
