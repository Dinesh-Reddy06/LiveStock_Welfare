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


class WeatherContext(BaseModel):
    """Returned by both GET /health-reports/{id}/weather and
    GET /official/alerts/{id}/weather — the same shape either way, since
    both are just "weather + advisories for one location", authorized by
    their respective existing endpoints."""

    location_id: str
    weather: Optional[WeatherSnapshot] = None
    advisories: List[EnvironmentalAdvisory] = Field(default_factory=list)
    unavailable_reason: Optional[str] = None
