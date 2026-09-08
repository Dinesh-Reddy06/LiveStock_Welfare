"""
Response models for Phase 7: Weather & Environmental Intelligence.

Deliberately small: one real, honestly-labeled weather reading per
location (never fabricated — `weather` is `None` when no data could be
resolved, with a plain-language `unavailable_reason` instead of an error),
plus a short list of simple, explainable environmental advisories derived
from it. This is general livestock-care awareness, not a diagnosis, and it
never feeds into or changes the Triage Engine's risk score.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class WeatherSnapshot(BaseModel):
    """One real reading for a location — either just fetched live, or the
    most recent one on file when a fresh fetch wasn't possible (see
    weather_service.py's cache/fallback logic). `observed_at` always tells
    the truth about how old this reading actually is, so the frontend can
    show "as of ..." rather than imply this is necessarily live.

    PHASE 1 (item 5): `source` says which tier of the exact -> district ->
    state fallback chain this reading actually came from. "EXACT" (the
    default, and the only value this ever had before Phase 1) means the
    reading is genuinely for this location's own resolved coordinates —
    live or a stale-but-real reading previously fetched for it. "DISTRICT"
    / "STATE" mean this location itself has no reading of its own (never
    fetched, and a live fetch just failed) and this is a real, recent
    reading borrowed from another location in the same district/state —
    never fabricated, just a coarser-grained honest approximation, which is
    why `location_id` below still names the location that was actually
    asked about, not the one the reading was borrowed from."""

    location_id: str
    temperature_c: Optional[float] = None
    humidity_percent: Optional[float] = None
    rainfall_mm: Optional[float] = None
    weather_condition: Optional[str] = None
    observed_at: datetime
    source: str = "EXACT"


class EnvironmentalAdvisory(BaseModel):
    code: str
    title: str
    message: str


class WeatherHealthRisk(BaseModel):
    """A livestock health risk that current conditions may make more likely.

    CONTEXTUAL, NEVER DIAGNOSTIC. This says "wet conditions can favour foot
    problems, so check feet" — it never says an animal has anything, and it
    is completely separate from the triage engine: nothing here reads a
    health report, and nothing here influences a triage or community risk
    level. The wording is deliberately hedged ("may increase the risk of",
    "monitor for") and every item names the reading that raised it, so a
    farmer can see exactly why they are being shown it.
    """

    code: str
    title: str
    # What to watch for, phrased as possibility rather than fact.
    message: str
    # The plain-language observation behind it, e.g. "Humidity is around 86%".
    because: str


class DailyEnvironment(BaseModel):
    """One day of aggregated environmental readings across an official's
    jurisdiction.

    HONESTY RULES, which the aggregation in weather_service enforces:

      * A day with no observation on file is NOT emitted, and is never
        emitted as zero. "We have no reading for the 14th" and "it was 0°C
        on the 14th" are completely different claims, and the disease
        trend chart next to this one legitimately DOES zero-fill (a day
        with no reports really did have zero reports). Conflating the two
        would put invented weather on a surveillance screen.
      * `max_rainfall_mm` is the single largest reading seen that day, not
        a sum. Each observation carries "recent rainfall" for its own
        location, so adding several of them together would invent a total
        that nobody measured.
      * `observation_count` / `location_count` travel with every day so the
        UI can say how thin the evidence is instead of drawing a confident
        line through two data points.
    """

    date: str
    avg_temperature_c: Optional[float] = None
    min_temperature_c: Optional[float] = None
    max_temperature_c: Optional[float] = None
    avg_humidity_percent: Optional[float] = None
    max_rainfall_mm: Optional[float] = None
    observation_count: int = 0
    location_count: int = 0


class EnvironmentalConditionCount(BaseModel):
    """How often one reported sky condition ("Overcast", "Light rain", ...)
    appeared across the window. Straight observation counts — no modelling."""

    condition: str
    count: int


class EnvironmentalRiskTrend(BaseModel):
    """PREVALENCE of one weather-linked livestock health risk across the
    window, rather than whether it happens to hold right this minute.

    This is the difference between the farmer view and the official view of
    the same underlying rule set. A farmer asks "should I check my animals'
    feet today?"; an official asks "have wet-ground conditions been
    persistent across my district this month, and does that line up with
    the lameness reports I am seeing?". Same thresholds
    (weather_service._health_risks_for), aggregated instead of instantaneous.

    It remains contextual, never diagnostic, and — like every other weather
    output in this system — it does not feed the triage or surveillance
    engines. An outbreak signal must come from reports.
    """

    code: str
    title: str
    message: str
    # Distinct calendar days in the window on which some observation in the
    # jurisdiction met this risk's threshold.
    days_present: int
    # Distinct locations that saw it, so "one village for a month" and
    # "twelve villages for two days" do not read identically.
    location_count: int
    first_seen: str
    last_seen: str


class EnvironmentalTrends(BaseModel):
    """GET /official/trends/environment — weather as surveillance context.

    Deliberately NOT a WeatherContext. A current-conditions widget answers
    "what is it like outside right now", which is a farmer's question; this
    answers "what have environmental conditions been doing across my
    jurisdiction over the same window as the disease trends I am reading",
    which is an official's. It is designed to be read alongside the report,
    symptom and geographic trends on the same page, not on its own.

    Everything here is derived from real stored `weather_observations` rows.
    Coverage is reported rather than hidden: `observation_count`,
    `observed_location_count` and `jurisdiction_location_count` let the UI
    say plainly how much of the jurisdiction this actually covers, because
    environmental history in this system accumulates only as weather is
    looked up, and pretending otherwise on a decision-support screen would
    be worse than showing a thin chart.
    """

    window_days: int
    daily: List[DailyEnvironment] = Field(default_factory=list)
    condition_distribution: List[EnvironmentalConditionCount] = Field(default_factory=list)
    risk_trends: List[EnvironmentalRiskTrend] = Field(default_factory=list)
    observation_count: int = 0
    observed_location_count: int = 0
    # None means the official is unscoped (nationwide) — there is no
    # meaningful denominator to report coverage against.
    jurisdiction_location_count: Optional[int] = None
    unavailable_reason: Optional[str] = None


class WeatherContext(BaseModel):
    """Returned by both GET /health-reports/{id}/weather and
    GET /official/alerts/{id}/weather — the same shape either way, since
    both are just "weather + advisories for one location", authorized by
    their respective existing endpoints."""

    location_id: str
    weather: Optional[WeatherSnapshot] = None
    advisories: List[EnvironmentalAdvisory] = Field(default_factory=list)
    # Weather-linked livestock health risks, shown on the Farmer dashboard
    # under "Weather-Related Livestock Health Risks". Contextual only — see
    # WeatherHealthRisk. Empty when conditions are unremarkable, which is a
    # meaningful answer in itself rather than something to pad.
    health_risks: List[WeatherHealthRisk] = Field(default_factory=list)
    unavailable_reason: Optional[str] = None
