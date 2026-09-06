"""
PHASE 2 (2026), items 6/7/8: the ADMIN-only professional verification
dashboard API. Every endpoint here depends on `require_admin` -- a real,
separate role from OFFICIAL/GOVERNMENT_OFFICIAL (item 6/8), never
self-selectable at signup (see app/models/profile.py's ADMIN_ROLE note) --
so a non-admin caller (including a GOVERNMENT_OFFICIAL) gets a 403 from the
same dependency every other role-gated router in this project uses, not a
bespoke check here.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from typing import List, Optional

from app.auth.dependencies import AuthenticatedUser, require_admin
from app.models.verification import ApplicationSummary, RejectApplicationRequest
from app.services import verification_service

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/applications", response_model=List[ApplicationSummary])
def list_applications(
    status: Optional[str] = Query(default=None, description="Filter to PENDING/APPROVED/REJECTED"),
    _current: AuthenticatedUser = Depends(require_admin),
) -> List[ApplicationSummary]:
    return verification_service.list_applications(status_filter=status)


@router.get("/applications/{profile_id}", response_model=ApplicationSummary)
def get_application(profile_id: str, _current: AuthenticatedUser = Depends(require_admin)) -> ApplicationSummary:
    try:
        return verification_service.get_application(profile_id)
    except verification_service.VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/applications/{profile_id}/documents/{document_id}")
def get_application_document(
    profile_id: str, document_id: str, _current: AuthenticatedUser = Depends(require_admin)
) -> Response:
    """Streams the document's actual bytes through the backend -- never a
    stored/public URL (item 3). `profile_id` in the path is not itself used
    to fetch the file (the document row is looked up by its own id), but is
    required on the route so the admin UI's link always names both the
    application and the document it belongs to."""
    try:
        content, storage_path, filename = verification_service.get_document_content(document_id)
    except verification_service.VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    import mimetypes

    content_type = mimetypes.guess_type(filename or storage_path)[0] or "application/octet-stream"
    return Response(content=content, media_type=content_type)


@router.post("/applications/{profile_id}/approve", response_model=ApplicationSummary)
def approve_application(
    profile_id: str, current: AuthenticatedUser = Depends(require_admin)
) -> ApplicationSummary:
    try:
        return verification_service.approve_application(profile_id, admin_id=current.user_id)
    except verification_service.VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/applications/{profile_id}/reject", response_model=ApplicationSummary)
def reject_application(
    profile_id: str, payload: RejectApplicationRequest, current: AuthenticatedUser = Depends(require_admin)
) -> ApplicationSummary:
    try:
        return verification_service.reject_application(profile_id, admin_id=current.user_id, reason=payload.reason)
    except verification_service.VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
