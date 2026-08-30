from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.auth.dependencies import AuthenticatedUser, require_profile, require_role
from app.models.health_report import HealthReportCreate, HealthReportDetail, HealthReportListItem, HealthReportResponse
from app.models.media import MediaOut
from app.services import health_report_service, media_service
from app.services.health_report_service import HealthReportError
from app.services.media_service import MediaError

router = APIRouter(prefix="/health-reports", tags=["health-reports"])

# Field workers may file reports on a farmer's behalf; officials use a
# separate case-management view (not this submission/self-service surface).
_REPORTER_ROLES = ("FARMER", "FIELD_WORKER")


@router.post("", response_model=HealthReportResponse, status_code=201)
async def create_health_report(
    payload: HealthReportCreate,
    current: AuthenticatedUser = Depends(require_role(*_REPORTER_ROLES)),
) -> HealthReportResponse:
    try:
        return health_report_service.submit_health_report(current.user_id, payload)
    except HealthReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/me", response_model=List[HealthReportListItem])
async def list_my_health_reports(
    current: AuthenticatedUser = Depends(require_role(*_REPORTER_ROLES)),
) -> List[HealthReportListItem]:
    return health_report_service.list_reports_for_farmer(current.user_id)


@router.get("/{report_id}", response_model=HealthReportDetail)
async def get_health_report(
    report_id: str, current: AuthenticatedUser = Depends(require_profile)
) -> HealthReportDetail:
    # Open to any authenticated role with a profile (farmer, field worker,
    # veterinarian) — the actual "can this caller see THIS report" decision
    # is enforced inside the service layer (health_report_service._can_view),
    # not by the route's role list, so it holds regardless of how this
    # endpoint is called.
    try:
        return health_report_service.get_report_detail(
            report_id, viewer_role=current.profile.role, viewer_user_id=current.user_id
        )
    except HealthReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/{report_id}/request-assistance", response_model=HealthReportDetail)
async def request_veterinary_assistance(
    report_id: str, current: AuthenticatedUser = Depends(require_role(*_REPORTER_ROLES))
) -> HealthReportDetail:
    """Available regardless of triage level — a farmer may ask for help even
    on a LOW result. Idempotent: calling this again after assistance was
    already requested just returns the current state."""
    try:
        return health_report_service.request_assistance(report_id, current.user_id)
    except HealthReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/{report_id}/media", response_model=MediaOut, status_code=201)
async def upload_report_media(
    report_id: str,
    file: UploadFile = File(...),
    current: AuthenticatedUser = Depends(require_role(*_REPORTER_ROLES)),
) -> MediaOut:
    content = await file.read()
    try:
        return media_service.upload_media(
            report_id=report_id,
            farmer_id=current.user_id,
            filename=file.filename or "upload",
            content_type=file.content_type or "application/octet-stream",
            file_bytes=content,
        )
    except MediaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete("/{report_id}/media/{media_id}", status_code=204)
async def delete_report_media(
    report_id: str,  # noqa: ARG001 - kept in the path for a clear, RESTful URL; ownership is checked via media_id
    media_id: str,
    current: AuthenticatedUser = Depends(require_role(*_REPORTER_ROLES)),
) -> None:
    try:
        media_service.delete_media(media_id, current.user_id)
    except MediaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
