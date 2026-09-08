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
    # Real coordinates when this location has one on file (see
    # weather_service's resolution ladder, which writes back whatever it
    # resolves). Never invented: a location with no coordinate at all is
    # listed without a map position rather than placed somewhere plausible.
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    # How precise that coordinate actually is: EXACT (this place's own
    # position), DISTRICT or STATE (a real published centroid standing in,
    # because the village itself could not be geocoded). The map MUST render
    # the coarse ones differently and label them -- drawing a state centroid
    # as a village marker would put an outbreak in the wrong place, which is
    # the one thing a surveillance map must never do.
    coordinate_precision: Optional[str] = None
    block: Optional[str] = None
    report_count: int
    # Distinct households that reported here. This — not report_count — is
    # what the village risk score is built on, for the same reason the
    # surveillance engine counts reporters: one farmer filing ten reports is
    # one farm, and must not make their village look like an outbreak.
    reporter_count: int = 0
    high_urgent_count: int
    active_alert_count: int
    # The most severe COMMUNITY alert level currently active here
    # (LOW/MEDIUM/HIGH from the surveillance engine), or None when there is
    # no active alert. The map colours from THIS -- the engine's own
    # classification -- rather than re-deriving a severity from raw counts,
    # so the map can never disagree with the alert list about how bad an
    # area is.
    max_alert_level: Optional[str] = None
    risk_score: float


class BlockRisk(BaseModel):
    block: Optional[str] = None
    report_count: int
    reporter_count: int = 0
    high_urgent_count: int
    active_alert_count: int
    # The most severe COMMUNITY alert level currently active here
    # (LOW/MEDIUM/HIGH from the surveillance engine), or None when there is
    # no active alert. The map colours from THIS -- the engine's own
    # classification -- rather than re-deriving a severity from raw counts,
    # so the map can never disagree with the alert list about how bad an
    # area is.
    max_alert_level: Optional[str] = None
    risk_score: float
    villages: List[VillageRisk] = Field(default_factory=list)


class DistrictRisk(BaseModel):
    district: str
    # Which State/UT this district belongs to. Needed by the map, and to
    # disambiguate district names that repeat across states.
    state: str = ""
    rank: int
    report_count: int
    reporter_count: int = 0
    high_urgent_count: int
    active_alert_count: int
    # How many villages in this district have any activity at all, and how
    # many are actually carrying a community alert. Spread across villages is
    # the district-level signal — a district is not simply the sum of its
    # villages' severity (see the geospatial rollup in official_service).
    village_count: int = 0
    affected_village_count: int = 0
    # The most severe COMMUNITY alert level currently active here
    # (LOW/MEDIUM/HIGH from the surveillance engine), or None when there is
    # no active alert. The map colours from THIS -- the engine's own
    # classification -- rather than re-deriving a severity from raw counts,
    # so the map can never disagree with the alert list about how bad an
    # area is.
    max_alert_level: Optional[str] = None
    risk_score: float
    blocks: List[BlockRisk] = Field(default_factory=list)


class StateRisk(BaseModel):
    """A State/UT rollup, for the national view of the risk map.

    `latitude`/`longitude` are the approximate state centroid from the
    bundled reference data — used only to position the state's marker, never
    presented as a measurement.
    """

    state: str
    rank: int
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    report_count: int
    reporter_count: int = 0
    high_urgent_count: int
    active_alert_count: int
    district_count: int = 0
    affected_district_count: int = 0
    # The most severe COMMUNITY alert level currently active here
    # (LOW/MEDIUM/HIGH from the surveillance engine), or None when there is
    # no active alert. The map colours from THIS -- the engine's own
    # classification -- rather than re-deriving a severity from raw counts,
    # so the map can never disagree with the alert list about how bad an
    # area is.
    max_alert_level: Optional[str] = None
    risk_score: float
    districts: List[DistrictRisk] = Field(default_factory=list)


class GeospatialRiskData(BaseModel):
    window_days: int
    # True once at least one village in the result carries real geocoded
    # coordinates. The map uses this to decide between plotting village
    # markers and showing state/district level only -- an honest signal, not
    # a reason to invent positions.
    has_coordinates: bool
    # Ranked flat list of districts (the drill-down table).
    districts: List[DistrictRisk] = Field(default_factory=list)
    # The same activity grouped State -> District -> Village, which is what
    # the India map draws. Kept alongside `districts` rather than replacing
    # it so the ranked table and the map read the same numbers.
    states: List[StateRisk] = Field(default_factory=list)
