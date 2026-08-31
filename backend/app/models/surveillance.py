"""
Response models for the Community Disease Surveillance & Early Warning
phase — the Official/Public Health dashboard, early-warning alerts, and
aggregated trends. Deliberately carries no farmer identity/contact fields
anywhere in this file: surveillance data is community-level by design (see
official_service.py's ContributingReportSummary selection).
"""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from app.models.reference import LocationOut

ALERT_TYPES = ("SYMPTOM_CLUSTER", "HIGH_MORTALITY", "UNUSUAL_INCREASE")
ALERT_RISK_LEVELS = ("LOW", "MEDIUM", "HIGH")
ALERT_STATUSES = ("ACTIVE", "INVESTIGATING", "RESOLVED")


class AlertListItem(BaseModel):
    id: str
    alert_type: str
    risk_level: str
    risk_score: float
    status: str
    location: Optional[LocationOut] = None
    description: str
    report_count: int
    window_start: Optional[datetime] = None
    window_end: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class ContributingReportSummary(BaseModel):
    """A minimal, PII-free view of a report contributing to an alert — no
    reporter name/phone/id. See the brief's "do not expose unnecessary
    individual farmer contact information in surveillance dashboards"."""

    id: str
    animal_type: str
    affected_count: int
    death_count: int
    triage_level: Optional[str] = None
    condition_trend: Optional[str] = None
    created_at: datetime


class AlertDetail(BaseModel):
    id: str
    alert_type: str
    risk_level: str
    risk_score: float
    status: str
    location: Optional[LocationOut] = None
    description: str
    signals: List[str] = Field(default_factory=list)
    report_count: int
    window_start: Optional[datetime] = None
    window_end: Optional[datetime] = None
    contributing_reports: List[ContributingReportSummary] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AlertStatusUpdate(BaseModel):
    status: Literal["ACTIVE", "INVESTIGATING", "RESOLVED"]


class DashboardSummary(BaseModel):
    total_reports: int
    recent_reports_7d: int
    active_cases: int
    high_urgent_reports: int
    active_alerts: int
    recent_alerts: List[AlertListItem] = Field(default_factory=list)


class DailyCount(BaseModel):
    date: str
    count: int


class SeverityCount(BaseModel):
    level: str
    count: int


class SymptomCount(BaseModel):
    code: str
    count: int


class AnimalTypeCount(BaseModel):
    animal_type: str
    count: int


class LocationCount(BaseModel):
    location: LocationOut
    report_count: int
    high_urgent_count: int


class TrendsData(BaseModel):
    window_days: int
    reports_over_time: List[DailyCount] = Field(default_factory=list)
    severity_distribution: List[SeverityCount] = Field(default_factory=list)
    top_symptoms: List[SymptomCount] = Field(default_factory=list)
    animal_type_distribution: List[AnimalTypeCount] = Field(default_factory=list)
    location_distribution: List[LocationCount] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026), req #17: Geospatial
# Risk Mapping. `locations.latitude`/`longitude` are not reliably populated
# in this deployment (see app/services/weather_service.py's own docstring on
# the same fact) -- per the requirement, that means this deliberately does
# NOT render a map or invent coordinates. Instead it's a village -> block ->
# district hierarchy of REAL report/alert activity, ranked by a simple,
# explainable risk score -- the same "plain numeric cutoffs, one clear
# reason" style already used by the Triage Engine and weather advisories.
# This is risk intelligence BY geography (which areas need attention and
# why), not a decorative visualization.
# ---------------------------------------------------------------------------


class VillageRisk(BaseModel):
    village: str
    district: str
    block: Optional[str] = None
    report_count: int
    high_urgent_count: int
    active_alert_count: int
    risk_score: float


class BlockRisk(BaseModel):
    block: Optional[str] = None
    report_count: int
    high_urgent_count: int
    active_alert_count: int
    risk_score: float
    villages: List[VillageRisk] = Field(default_factory=list)


class DistrictRisk(BaseModel):
    district: str
    rank: int
    report_count: int
    high_urgent_count: int
    active_alert_count: int
    risk_score: float
    blocks: List[BlockRisk] = Field(default_factory=list)


class GeospatialRiskData(BaseModel):
    window_days: int
    # Always False in this deployment (no reliably-populated coordinates) --
    # kept explicit rather than silently omitted, so the frontend can show
    # an honest "table/ranking, not a map" explanation instead of implying a
    # map was considered and is just temporarily empty.
    has_coordinates: bool
    districts: List[DistrictRisk] = Field(default_factory=list)
