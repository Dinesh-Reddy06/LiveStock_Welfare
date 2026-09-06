from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.dependencies import AuthenticatedUser, require_role
from app.models.escalation import CaseEscalationDetail, CaseEscalationListItem, CaseEscalationStatusUpdate, ESCALATION_STATUSES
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
from app.services import escalation_service, official_service, weather_service
from app.services.escalation_service import EscalationError
from app.services.official_service import OfficialError

router = APIRouter(prefix="/official", tags=["official"])

# MAJOR PHASE 1, section G: an official's case-escalation queue — same role
# guard, own path prefix as the rest of this router.
escalations_router = APIRouter(prefix="/official/escalations", tags=["official"])

# Community-level surveillance data is for the Official/Public Health role
# only — farmers and veterinarians have their own dedicated workflows and
# must not see this. Enforced here (backend), not just by hiding UI links.
_OFFICIAL_ROLE = ("OFFICIAL",)

_NO_SAVED_LOCATION_MESSAGE = "Set a saved location on your profile to see environmental context here."


@router.get("/dashboard", response_model=DashboardSummary)
def get_dashboard(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> DashboardSummary:
    # Scoped to the caller's jurisdiction districts (see
    # official_service._jurisdiction_location_ids) — an official assigned
    # to District A never sees District B's counts, alerts, or cases.
    return official_service.get_dashboard_summary(current.user_id)


@router.get("/alerts", response_model=List[AlertListItem])
def list_alerts(
    status: Optional[str] = Query(default=None, description=f"Filter by one of {ALERT_STATUSES}"),
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> List[AlertListItem]:
    return official_service.list_alerts(current.user_id, status)


@router.post("/alerts/recompute", response_model=List[AlertListItem])
def recompute_alerts(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> List[AlertListItem]:
    """Manually re-run the early-warning engine across every location with
    recent activity. Normally alerts refresh automatically as new reports
    come in (see health_report_service.submit_health_report) — this exists
    for backfilling after seeding demo data, or refreshing on demand. The
    scan itself is always system-wide; only the alerts returned to this
    caller are filtered to their jurisdiction (see official_service)."""
    return official_service.recompute_all_alerts(current.user_id)


@router.get("/alerts/{alert_id}", response_model=AlertDetail)
def get_alert(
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
    return await weather_service.get_weather_context_async(detail.location.id)


@router.put("/alerts/{alert_id}/status", response_model=AlertDetail)
def update_alert_status(
    alert_id: str,
    payload: AlertStatusUpdate,
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> AlertDetail:
    try:
        return official_service.update_alert_status(current.user_id, alert_id, payload.status)
    except OfficialError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/trends", response_model=TrendsData)
def get_trends(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> TrendsData:
    return official_service.get_trends(current.user_id)


@router.get("/trends/weather", response_model=WeatherContext)
async def get_trends_weather(current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))) -> WeatherContext:
    """FINAL REMAINING FIXES pass, feature change: environmental context for
    the Official Trends/Analytics page, presented alongside disease/report
    trends rather than as a standalone farmer-facing weather widget (see
    frontend/src/pages/OfficialTrendsPage.tsx and the removed
    FarmerWeatherCard). The Trends page is an aggregate over the official's
    whole jurisdiction, not one report/alert's location, so this resolves
    weather for the official's OWN registered location (`profile.location_id`
    -- every role registers one real address at signup, same field
    `GET /profiles/me/weather` already uses for farmers) as a reasonable,
    genuinely-available anchor point, rather than inventing a fake
    "jurisdiction-wide" location that doesn't exist as a single point.
    Self-service by construction (always the CALLER's own location), so
    `require_role` is the whole authorization check. Fetched on its own
    endpoint -- same pattern as every other weather endpoint in this backend
    -- so a slow/unavailable provider can never delay or block the rest of
    the Trends page."""
    location_id = current.profile.location_id
    if not location_id:
        return WeatherContext(
            location_id="", weather=None, advisories=[], unavailable_reason=_NO_SAVED_LOCATION_MESSAGE
        )
    return await weather_service.get_weather_context_async(location_id)


@router.get("/geospatial-risk", response_model=GeospatialRiskData)
def get_geospatial_risk(
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> GeospatialRiskData:
    """req #17: village/block/district risk ranking from real report/alert
    activity — see official_service.get_geospatial_risk's docstring for why
    this is a ranked hierarchy rather than a map."""
    return official_service.get_geospatial_risk(current.user_id)


@escalations_router.get("", response_model=List[CaseEscalationListItem])
def list_escalations(
    status: Optional[str] = Query(default=None, description=f"Filter by one of {ESCALATION_STATUSES}"),
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> List[CaseEscalationListItem]:
    """Scoped to the caller's jurisdiction districts — same fallback rule as
    every other official_service/escalation_service list here: unconfigured
    jurisdiction means unscoped, sees everything."""
    return escalation_service.list_escalations(current.user_id, status)


@escalations_router.get("/{escalation_id}", response_model=CaseEscalationDetail)
def get_escalation(
    escalation_id: str, current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE))
) -> CaseEscalationDetail:
    try:
        return escalation_service.get_escalation_detail(current.user_id, escalation_id)
    except EscalationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@escalations_router.put("/{escalation_id}/status", response_model=CaseEscalationDetail)
def update_escalation_status(
    escalation_id: str,
    payload: CaseEscalationStatusUpdate,
    current: AuthenticatedUser = Depends(require_role(*_OFFICIAL_ROLE)),
) -> CaseEscalationDetail:
    try:
        return escalation_service.update_escalation_status(current.user_id, escalation_id, payload)
    except EscalationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

# PHASE 1 (item 3 & 10): the old GET/PUT /official/jurisdictions endpoints
# were removed here. An official now registers exactly ONE jurisdiction
# district (plus state, department, designation) once at signup, and it's
# display-only afterward — already part of GET /profiles/me's response
# (`Profile.primary_district`), so a separate fetch/edit surface is no
# longer needed.
