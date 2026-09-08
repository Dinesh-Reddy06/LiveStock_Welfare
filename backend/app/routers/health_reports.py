from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile

from app.auth.dependencies import AuthenticatedUser, require_profile, require_role
from app.models.health_report import HealthReportCreate, HealthReportDetail, HealthReportListItem, HealthReportResponse
from app.models.media import MediaOut
from app.models.weather import WeatherContext
from app.services import health_report_service, media_service, weather_service
from app.services.health_report_service import HealthReportError
from app.services.media_service import MediaError

router = APIRouter(prefix="/health-reports", tags=["health-reports"])

# Farmers file their own reports; officials use a separate case-management
# view (not this submission/self-service surface). PARA_VET/VETERINARIAN
# never submit a health report themselves either -- their workflows start
# once assistance has been requested (see vet_case_service/para_vet_service).
_REPORTER_ROLES = ("FARMER",)


@router.post("", response_model=HealthReportResponse, status_code=201)
def create_health_report(
    payload: HealthReportCreate,
    background_tasks: BackgroundTasks,
    current: AuthenticatedUser = Depends(require_role(*_REPORTER_ROLES)),
) -> HealthReportResponse:
    """Save a farmer's report and return their triage result immediately.

    The community surveillance re-scan for this location is handed to
    `background_tasks` rather than run inline: it costs ~8-15 Supabase round
    trips, and the farmer has no reason to wait for it. The report row, the
    symptom links and the triage result are all already committed by the
    time this returns — only the alert refresh is deferred.
    """
    try:
        return health_report_service.submit_health_report(
            current.user_id, payload, schedule=background_tasks.add_task
        )
    except HealthReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/me", response_model=List[HealthReportListItem])
def list_my_health_reports(
    current: AuthenticatedUser = Depends(require_role(*_REPORTER_ROLES)),
) -> List[HealthReportListItem]:
    return health_report_service.list_reports_for_farmer(current.user_id)


@router.get("/{report_id}", response_model=HealthReportDetail)
def get_health_report(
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


@router.get("/{report_id}/weather", response_model=WeatherContext)
async def get_health_report_weather(
    report_id: str, current: AuthenticatedUser = Depends(require_profile)
) -> WeatherContext:
    """Environmental context (Phase 7) for this report's actual incident
    location — general livestock-care awareness only, never a diagnosis and
    never fed back into triage. This reuses get_report_detail purely to
    inherit its existing authorization check (the same "can this viewer see
    THIS report" rule, including the 404-not-403 privacy behaviour); no new
    access-control logic is introduced by this endpoint. Fetched separately
    from the report detail itself so a slow/unavailable weather provider can
    never delay or block loading the report."""
    try:
        detail = health_report_service.get_report_detail(
            report_id, viewer_role=current.profile.role, viewer_user_id=current.user_id
        )
    except HealthReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return await weather_service.get_weather_context_async(detail.location.id)


@router.post("/{report_id}/request-assistance", response_model=HealthReportDetail)
def request_veterinary_assistance(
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
def delete_report_media(
    report_id: str,  # noqa: ARG001 - kept in the path for a clear, RESTful URL; ownership is checked via media_id
    media_id: str,
    current: AuthenticatedUser = Depends(require_role(*_REPORTER_ROLES)),
) -> None:
    try:
        media_service.delete_media(media_id, current.user_id)
    except MediaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
