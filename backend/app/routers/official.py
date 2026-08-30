from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.dependencies import AuthenticatedUser, require_role
from app.models.surveillance import (
    ALERT_STATUSES,
    AlertDetail,
    AlertListItem,
    AlertStatusUpdate,
    DashboardSummary,
    TrendsData,
)
from app.services import official_service
from app.services.official_service import OfficialError

router = APIRouter(prefix="/official", tags=["official"])

# Community-level surveillance data is for the Official/Public Health role
# only — farmers and veterinarians have their own dedicated workflows and
# must not see this. Enforced here (backend), not just by hiding UI links.
_OFFICIAL_ROLE = ("OFFICIAL",)


@router.get("/dashboard", response_model=DashboardSummary)
async def get_dashboard(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> DashboardSummary:
    return official_service.get_dashboard_summary()


@router.get("/alerts", response_model=List[AlertListItem])
async def list_alerts(
    status: Optional[str] = Query(default=None, description=f"Filter by one of {ALERT_STATUSES}"),
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> List[AlertListItem]:
    return official_service.list_alerts(status)


@router.post("/alerts/recompute", response_model=List[AlertListItem])
async def recompute_alerts(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> List[AlertListItem]:
    """Manually re-run the early-warning engine across every location with
    recent activity. Normally alerts refresh automatically as new reports
    come in (see health_report_service.submit_health_report) — this exists
    for backfilling after seeding demo data, or refreshing on demand."""
    return official_service.recompute_all_alerts()


@router.get("/alerts/{alert_id}", response_model=AlertDetail)
async def get_alert(
    alert_id: str, current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))
) -> AlertDetail:
    try:
        return official_service.get_alert_detail(alert_id)
    except OfficialError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.put("/alerts/{alert_id}/status", response_model=AlertDetail)
async def update_alert_status(
    alert_id: str,
    payload: AlertStatusUpdate,
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> AlertDetail:
    try:
        return official_service.update_alert_status(alert_id, payload.status)
    except OfficialError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/trends", response_model=TrendsData)
async def get_trends(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> TrendsData:
    return official_service.get_trends()
