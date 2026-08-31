from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.dependencies import AuthenticatedUser, require_role
from app.models.escalation import CaseEscalationDetail, CaseEscalationListItem, CaseEscalationStatusUpdate, ESCALATION_STATUSES
from app.models.geo import DistrictAssignment
from app.models.surveillance import (
    ALERT_STATUSES,
    AlertDetail,
    AlertListItem,
    AlertStatusUpdate,
    DashboardSummary,
    GeospatialRiskData,
    TrendsData,
)
from app.models.weather import WeatherContext
from app.services import escalation_service, geo_service, official_service, weather_service
from app.services.escalation_service import EscalationError
from app.services.geo_service import GeoError
from app.services.official_service import OfficialError

router = APIRouter(prefix="/official", tags=["official"])

# Separate router (different path prefix, same role guard) for an
# official's own jurisdiction configuration — see geo_service.py.
jurisdictions_router = APIRouter(prefix="/official/jurisdictions", tags=["official"])

# MAJOR PHASE 1, section G: an official's case-escalation queue — same role
# guard, own path prefix, same pattern as jurisdictions_router above.
escalations_router = APIRouter(prefix="/official/escalations", tags=["official"])

# Community-level surveillance data is for the Official/Public Health role
# only — farmers and veterinarians have their own dedicated workflows and
# must not see this. Enforced here (backend), not just by hiding UI links.
_OFFICIAL_ROLE = ("OFFICIAL",)


@router.get("/dashboard", response_model=DashboardSummary)
async def get_dashboard(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> DashboardSummary:
    # Scoped to the caller's jurisdiction districts (see
    # official_service._jurisdiction_location_ids) — an official assigned
    # to District A never sees District B's counts, alerts, or cases.
    return official_service.get_dashboard_summary(current.user_id)


@router.get("/alerts", response_model=List[AlertListItem])
async def list_alerts(
    status: Optional[str] = Query(default=None, description=f"Filter by one of {ALERT_STATUSES}"),
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> List[AlertListItem]:
    return official_service.list_alerts(current.user_id, status)


@router.post("/alerts/recompute", response_model=List[AlertListItem])
async def recompute_alerts(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> List[AlertListItem]:
    """Manually re-run the early-warning engine across every location with
    recent activity. Normally alerts refresh automatically as new reports
    come in (see health_report_service.submit_health_report) — this exists
    for backfilling after seeding demo data, or refreshing on demand. The
    scan itself is always system-wide; only the alerts returned to this
    caller are filtered to their jurisdiction (see official_service)."""
    return official_service.recompute_all_alerts(current.user_id)


@router.get("/alerts/{alert_id}", response_model=AlertDetail)
async def get_alert(
    alert_id: str, current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))
) -> AlertDetail:
    try:
        return official_service.get_alert_detail(current.user_id, alert_id)
    except OfficialError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/alerts/{alert_id}/weather", response_model=WeatherContext)
async def get_alert_weather(
    alert_id: str, current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))
) -> WeatherContext:
    """Environmental context (Phase 7) for the location an alert's reports
    are coming from — supporting context alongside surveillance info, never
    a change to the Surveillance Engine's own detection rules. Reuses
    get_alert_detail purely to inherit its existing jurisdiction check (an
    official outside this alert's district gets the same error this
    endpoint already raises for the alert itself); no new access-control
    logic is introduced here. Fetched separately from the alert detail so a
    slow/unavailable weather provider can never delay the dashboard."""
    try:
        detail = official_service.get_alert_detail(current.user_id, alert_id)
    except OfficialError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    if detail.location is None:
        # No resolvable location for this alert (should be rare) -- honest
        # "unavailable", not a fabricated location_id.
        return WeatherContext(
            location_id="", weather=None, advisories=[], unavailable_reason=weather_service.UNAVAILABLE_MESSAGE
        )
    return weather_service.get_weather_context(detail.location.id)


@router.put("/alerts/{alert_id}/status", response_model=AlertDetail)
async def update_alert_status(
    alert_id: str,
    payload: AlertStatusUpdate,
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> AlertDetail:
    try:
        return official_service.update_alert_status(current.user_id, alert_id, payload.status)
    except OfficialError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/trends", response_model=TrendsData)
async def get_trends(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> TrendsData:
    return official_service.get_trends(current.user_id)


@router.get("/geospatial-risk", response_model=GeospatialRiskData)
async def get_geospatial_risk(
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> GeospatialRiskData:
    """req #17: village/block/district risk ranking from real report/alert
    activity — see official_service.get_geospatial_risk's docstring for why
    this is a ranked hierarchy rather than a map."""
    return official_service.get_geospatial_risk(current.user_id)


@escalations_router.get("", response_model=List[CaseEscalationListItem])
async def list_escalations(
    status: Optional[str] = Query(default=None, description=f"Filter by one of {ESCALATION_STATUSES}"),
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> List[CaseEscalationListItem]:
    """Scoped to the caller's jurisdiction districts — same fallback rule as
    every other official_service/escalation_service list here: unconfigured
    jurisdiction means unscoped, sees everything."""
    return escalation_service.list_escalations(current.user_id, status)


@escalations_router.get("/{escalation_id}", response_model=CaseEscalationDetail)
async def get_escalation(
    escalation_id: str, current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))
) -> CaseEscalationDetail:
    try:
        return escalation_service.get_escalation_detail(current.user_id, escalation_id)
    except EscalationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@escalations_router.put("/{escalation_id}/status", response_model=CaseEscalationDetail)
async def update_escalation_status(
    escalation_id: str,
    payload: CaseEscalationStatusUpdate,
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> CaseEscalationDetail:
    try:
        return escalation_service.update_escalation_status(current.user_id, escalation_id, payload)
    except EscalationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@jurisdictions_router.get("", response_model=DistrictAssignment)
async def get_my_jurisdiction(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> DistrictAssignment:
    """The districts this official is responsible for. An empty list means
    "unscoped" — see official_service's fallback rules."""
    return DistrictAssignment(districts=geo_service.get_official_districts(current.user_id))


@jurisdictions_router.put("", response_model=DistrictAssignment)
async def set_my_jurisdiction(
    payload: DistrictAssignment, current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))
) -> DistrictAssignment:
    """Replace-all: the full list of districts this official is now
    responsible for."""
    try:
        return DistrictAssignment(districts=geo_service.set_official_districts(current.user_id, payload.districts))
    except GeoError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
