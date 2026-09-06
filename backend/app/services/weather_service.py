"""
Phase 7: Weather & Environmental Intelligence.

Real weather data, not fabricated: every `WeatherSnapshot` this module
returns was actually fetched from Open-Meteo (https://open-meteo.com) at
some point, or is a genuine past reading served again because a fresh
fetch wasn't possible. Open-Meteo was chosen specifically because its
forecast and geocoding APIs are free and require NO API key for this
project's usage level — which trivially satisfies "keep credentials on the
backend / never expose keys to the frontend" (there is nothing to expose)
and means no signup step is needed to run this project. If the project
later moves to a provider that does require a key, that key would be read
from Settings (app/core/config.py) exactly like the Supabase keys already
are, and STILL never sent to the frontend — the pattern is unchanged either
way, only the specific calls in this module would change.

CACHING: rather than adding a new in-memory cache or a new table, this
reuses the existing (previously empty) `weather_observations` table, whose
columns already match a single reading exactly (location_id, observed_at,
temperature, humidity, rainfall, weather_condition). A row younger than
WEATHER_CACHE_TTL_MINUTES is served straight from the database, with no
external call at all. Only once it's stale do we attempt a live fetch —
and if that live fetch fails for any reason (network error, timeout, rate
limit, malformed response, no resolvable location), we fall back to the
stale row rather than showing nothing, since a real-but-old reading is
still honest and still more useful than nothing. Only when there is truly
no reading at all (never fetched, and the live fetch also failed) does
this return `weather=None` — a plain "not available" state, never fake
numbers.

GRACEFUL DEGRADATION: every external call and every DB write in this
module is wrapped so failures here can only ever result in `None`/omitted
fields, never a raised exception — this module is called from a handful of
optional, best-effort endpoints (see routers/health_reports.py and
routers/official.py) and must never be capable of blocking farmer
reporting, triage, veterinary assistance, or surveillance, all of which
work identically whether or not this module can reach the internet.

LOCATION RESOLUTION: `locations.latitude`/`longitude` are used when
present. Per Phase 6's finding, they usually aren't populated yet, so this
falls back to Open-Meteo's geocoding API using the location's
village/district/state text — the same administrative-hierarchy signal
already relied on elsewhere in this project (see Phase 6's district-based
routing). Resolved coordinates are used only for that one API call and are
never written back to `locations` — this module only ever writes to
`weather_observations`.

PROGRESSIVE GEOCODING (Phase 7 polish): Open-Meteo's geocoding API is a
free-text place-name search over a database of populated places, not an
address parser -- it does not understand a hierarchical "village, district,
state" string, and most small/rural villages simply aren't indexed on their
own at all (districts and states, being larger administrative entities,
almost always are). A single combined query therefore often returned no
results even for a perfectly real, well-known location. This module now
tries progressively broader queries -- the bare village name, then the
village qualified by district/state/country, then district+state/country
alone -- and uses the first one that actually resolves, so a report from a
small village still gets (at minimum) district-level weather instead of
nothing. No coordinates are ever invented; every tier is a real geocoding
lookup, and if every tier fails, this degrades to the existing
cache/unavailable handling below exactly as before.
"""
import asyncio
import functools
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from app.core.supabase_client import get_supabase_admin
from app.models.weather import EnvironmentalAdvisory, WeatherContext, WeatherSnapshot

logger = logging.getLogger(__name__)

WEATHER_CACHE_TTL_MINUTES = 60
REQUEST_TIMEOUT_SECONDS = 4

# POST-TEST BUG REPORT fix (issues #1/#2): the hard ceiling every async
# caller waits on (see get_weather_context_async below) — comfortably above
# the worst realistic case (up to 3 sequential geocode tiers + 1 forecast
# call, each bounded by REQUEST_TIMEOUT_SECONDS above = ~16s), so a slow but
# genuinely working lookup still gets to finish, while a lookup that somehow
# ignores its own timeout (e.g. a DNS resolution stall) can never leave a
# caller — or the shared event loop, see below — waiting forever.
WEATHER_ASYNC_TIMEOUT_SECONDS = 18

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"

UNAVAILABLE_MESSAGE = "Weather data is not available for this location right now."

# A practical subset of the WMO weather codes Open-Meteo's `current.weather_code`
# returns — enough to give a farmer/vet/official a plain-language label, not
# an exhaustive meteorological classification.
_WEATHER_CODE_LABELS: Dict[int, str] = {
    0: "Clear sky",
    1: "Mostly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    56: "Freezing drizzle",
    57: "Freezing drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Freezing rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Light rain showers",
    81: "Rain showers",
    82: "Heavy rain showers",
    85: "Snow showers",
    86: "Snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Thunderstorm with hail",
}

# Simple, explainable thresholds -- same style as the Triage/Surveillance
# engines: plain numeric cutoffs, each backed by one clear reason. These are
# general livestock-care awareness, not a diagnosis, and never touch triage
# risk scoring.
HEAT_STRESS_TEMP_C = 35.0
HIGH_HUMIDITY_PERCENT = 80.0
HEAVY_RAINFALL_MM = 4.0

# This project targets India (SIH 2026; English/Telugu/Hindi). `locations`
# has no `country` column, so this is used only as free-text disambiguation
# in geocoding queries (e.g. distinguishing a state name that also exists
# elsewhere) and to prefer an India result when a bare village/town name
# geocodes ambiguously — never stored, never presented as fetched data.
_COUNTRY_HINT = "India"
_PREFERRED_COUNTRY_CODE = "IN"
# How many geocoding candidates to request per query so a same-named place
# in another country doesn't win just by being first in an unfiltered list.
_GEOCODE_CANDIDATE_COUNT = 5


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _parse_timestamp(value) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _http_get_json(url: str, params: dict) -> Optional[dict]:
    """Best-effort GET-JSON. Returns None on ANY failure — bad network,
    timeout, non-200, or a response that isn't valid JSON — never raises."""
    query = urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(f"{url}?{query}", timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError, OSError):
        logger.info("Weather provider request failed: %s", url, exc_info=True)
        return None


def _geocode(query: str) -> Optional[Tuple[float, float]]:
    """One geocoding lookup for one query string. Requests a few candidates
    (not just the top one) and prefers a result actually in India when the
    query was ambiguous enough to match places in more than one country --
    e.g. a bare village/town name shared with a place elsewhere. Falls back
    to the top result if nothing matches that preference, since an
    approximate real location is still better than none."""
    query = query.strip()
    if not query:
        return None
    data = _http_get_json(
        GEOCODING_URL, {"name": query, "count": _GEOCODE_CANDIDATE_COUNT, "language": "en", "format": "json"}
    )
    results = (data or {}).get("results") or []
    if not results:
        return None
    preferred = next((r for r in results if r.get("country_code") == _PREFERRED_COUNTRY_CODE), None)
    match = preferred or results[0]
    try:
        return float(match["latitude"]), float(match["longitude"])
    except (KeyError, TypeError, ValueError):
        return None


def _geocode_candidate_queries(location_row: dict) -> List[str]:
    """Progressively broader queries to try, in order -- see this module's
    docstring. A blank/missing field is simply skipped rather than leaving a
    stray comma in the query text."""
    village = (location_row.get("village") or "").strip()
    district = (location_row.get("district") or "").strip()
    state = (location_row.get("state") or "").strip()

    queries: List[str] = []
    if village:
        # 1. The specific village, bare -- geocoders match a real, indexed
        #    place name best on its own, without extra hierarchy text.
        queries.append(village)
    if village and (district or state):
        # 2. The same village, qualified by its wider administrative area,
        #    in case tier 1 was too ambiguous (matched the wrong place).
        queries.append(", ".join(filter(None, [village, district, state, _COUNTRY_HINT])))
    if district or state:
        # 3. Village dropped entirely -- most small/rural villages aren't in
        #    the geocoding database on their own, but their district almost
        #    always is, so this is the tier most likely to actually resolve.
        queries.append(", ".join(filter(None, [district, state, _COUNTRY_HINT])))
    return queries


def _resolve_coordinates(location_row: dict) -> Optional[Tuple[float, float]]:
    lat, lon = location_row.get("latitude"), location_row.get("longitude")
    if lat is not None and lon is not None:
        try:
            return float(lat), float(lon)
        except (TypeError, ValueError):
            pass
    for query in _geocode_candidate_queries(location_row):
        coords = _geocode(query)
        if coords is not None:
            return coords
    return None


def _fetch_forecast(lat: float, lon: float) -> Optional[dict]:
    data = _http_get_json(
        FORECAST_URL,
        {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code",
            "timezone": "auto",
        },
    )
    current = (data or {}).get("current")
    return current if isinstance(current, dict) else None


def _fetch_live_snapshot(location_id: str, location_row: dict) -> Optional[WeatherSnapshot]:
    coords = _resolve_coordinates(location_row)
    if coords is None:
        return None
    current = _fetch_forecast(*coords)
    if current is None:
        return None

    code = current.get("weather_code")
    condition = _WEATHER_CODE_LABELS.get(code) if isinstance(code, int) else None
    observed_at = now_utc()

    row = {
        "location_id": location_id,
        "observed_at": observed_at.isoformat(),
        "temperature": current.get("temperature_2m"),
        "humidity": current.get("relative_humidity_2m"),
        "rainfall": current.get("precipitation"),
        "weather_condition": condition,
    }
    try:
        get_supabase_admin().table("weather_observations").insert(row).execute()
    except Exception:  # noqa: BLE001 - persisting the cache row is best-effort; we still have the live reading
        logger.warning("Failed to persist weather observation for location %s", location_id, exc_info=True)

    return WeatherSnapshot(
        location_id=location_id,
        temperature_c=_as_float(current.get("temperature_2m")),
        humidity_percent=_as_float(current.get("relative_humidity_2m")),
        rainfall_mm=_as_float(current.get("precipitation")),
        weather_condition=condition,
        observed_at=observed_at,
    )


def _as_float(value) -> Optional[float]:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _latest_observation_row(location_id: str) -> Optional[dict]:
    result = (
        get_supabase_admin()
        .table("weather_observations")
        .select("*")
        .eq("location_id", location_id)
        .order("observed_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = result.data or []
    return rows[0] if rows else None


def _snapshot_from_row(row: dict, *, location_id: Optional[str] = None, source: str = "EXACT") -> WeatherSnapshot:
    """Builds a snapshot from a `weather_observations` row. `location_id`
    defaults to the row's own location -- pass the originally-requested
    location's id when this row was borrowed from a different (nearby) one
    (see `_nearby_snapshot` below), so the response always reports weather
    "for" the location that was actually asked about."""
    return WeatherSnapshot(
        location_id=location_id or row["location_id"],
        temperature_c=_as_float(row.get("temperature")),
        humidity_percent=_as_float(row.get("humidity")),
        rainfall_mm=_as_float(row.get("rainfall")),
        weather_condition=row.get("weather_condition"),
        observed_at=_parse_timestamp(row["observed_at"]),
        source=source,
    )


def _is_fresh(row: dict) -> bool:
    cutoff = now_utc() - timedelta(minutes=WEATHER_CACHE_TTL_MINUTES)
    return _parse_timestamp(row["observed_at"]) >= cutoff


def _location_ids_sharing(column: str, value: Optional[str], *, exclude_id: str) -> List[str]:
    """All `locations.id`s (other than `exclude_id`) whose `column` exactly
    matches `value` -- used only to find candidates for the district/state
    weather fallback tiers below. Best-effort: any DB error just yields no
    candidates, same as "nothing found" (see PHASE 1 item 5)."""
    value = (value or "").strip()
    if not value:
        return []
    try:
        result = get_supabase_admin().table("locations").select("id").eq(column, value).execute()
    except Exception:  # noqa: BLE001
        logger.warning("Failed to list locations sharing %s=%r for weather fallback", column, value, exc_info=True)
        return []
    return [row["id"] for row in (result.data or []) if row.get("id") != exclude_id]


def _freshest_observation(location_ids: List[str]) -> Optional[dict]:
    """The single most recent `weather_observations` row among the given
    location ids, if any -- real data other locations already have on file,
    used only to borrow a nearby reading (see `_nearby_snapshot`)."""
    if not location_ids:
        return None
    try:
        result = (
            get_supabase_admin()
            .table("weather_observations")
            .select("*")
            .in_("location_id", location_ids)
            .order("observed_at", desc=True)
            .limit(1)
            .execute()
        )
    except Exception:  # noqa: BLE001
        logger.warning("Failed to read nearby weather observations", exc_info=True)
        return None
    rows = result.data or []
    return rows[0] if rows else None


def _nearby_snapshot(location_id: str, location_row: dict) -> Optional[WeatherSnapshot]:
    """PHASE 1 (item 5): required district-level (then state/regional)
    fallback tier. Only reached when this exact location has genuinely no
    reading of its own (never cached, and a live fetch just failed) --
    borrows the freshest real reading already on file for another location
    in the same district, then the same state, rather than jumping straight
    to "unavailable". Still never fabricated: every value here is a real
    past reading for a real nearby location; `WeatherSnapshot.source` says
    which tier it came from so the UI can be honest about it."""
    district = location_row.get("district")
    district_ids = _location_ids_sharing("district", district, exclude_id=location_id)
    row = _freshest_observation(district_ids)
    if row:
        return _snapshot_from_row(row, location_id=location_id, source="DISTRICT")

    state = location_row.get("state")
    state_ids = _location_ids_sharing("state", state, exclude_id=location_id)
    row = _freshest_observation(state_ids)
    if row:
        return _snapshot_from_row(row, location_id=location_id, source="STATE")

    return None


def _get_or_fetch_snapshot(location_id: str) -> Optional[WeatherSnapshot]:
    try:
        cached_row = _latest_observation_row(location_id)
    except Exception:  # noqa: BLE001 - a cache-read failure shouldn't stop us from trying a live fetch
        logger.warning("Failed to read cached weather for location %s", location_id, exc_info=True)
        cached_row = None

    if cached_row and _is_fresh(cached_row):
        return _snapshot_from_row(cached_row)

    location_row = None
    try:
        result = get_supabase_admin().table("locations").select("*").eq("id", location_id).maybe_single().execute()
        location_row = result.data if result and result.data else None
    except Exception:  # noqa: BLE001
        logger.warning("Failed to load location %s for weather lookup", location_id, exc_info=True)

    live = _fetch_live_snapshot(location_id, location_row) if location_row else None
    if live is not None:
        return live

    # Live fetch didn't work out -- a genuine (if possibly stale) past
    # reading for this EXACT location is still better than nothing, and
    # it's never fabricated. Only when this location has no reading of its
    # own at all do we broaden to district, then state (see
    # `_nearby_snapshot`) -- exact data always wins over borrowed data,
    # however old, since it's still honestly this location's own reading.
    if cached_row:
        return _snapshot_from_row(cached_row)

    if location_row:
        nearby = _nearby_snapshot(location_id, location_row)
        if nearby is not None:
            return nearby

    return None


def _advisories_for(snapshot: WeatherSnapshot) -> List[EnvironmentalAdvisory]:
    advisories: List[EnvironmentalAdvisory] = []
    if snapshot.temperature_c is not None and snapshot.temperature_c >= HEAT_STRESS_TEMP_C:
        advisories.append(
            EnvironmentalAdvisory(
                code="HEAT_STRESS",
                title="High temperature",
                message=(
                    f"Current temperature is around {snapshot.temperature_c:.0f}°C. Ensure animals have "
                    "shade and adequate drinking water, and watch for signs of heat stress."
                ),
            )
        )
    if snapshot.humidity_percent is not None and snapshot.humidity_percent >= HIGH_HUMIDITY_PERCENT:
        advisories.append(
            EnvironmentalAdvisory(
                code="HIGH_HUMIDITY",
                title="High humidity",
                message=(
                    f"Humidity is around {snapshot.humidity_percent:.0f}%. Keep housing/bedding areas dry "
                    "and well-ventilated for livestock comfort and hygiene."
                ),
            )
        )
    if snapshot.rainfall_mm is not None and snapshot.rainfall_mm >= HEAVY_RAINFALL_MM:
        advisories.append(
            EnvironmentalAdvisory(
                code="HEAVY_RAINFALL",
                title="Wet conditions",
                message=(
                    "Recent rainfall has been significant. Check drainage around housing/water sources and "
                    "watch for insect/vector breeding in standing water."
                ),
            )
        )
    return advisories


def get_weather_context(location_id: str) -> WeatherContext:
    """Top-level entry point used by both new endpoints. Never raises."""
    try:
        snapshot = _get_or_fetch_snapshot(location_id)
    except Exception:  # noqa: BLE001 - absolute last resort; this function must never raise
        logger.warning("Unexpected error resolving weather for location %s", location_id, exc_info=True)
        snapshot = None

    if snapshot is None:
        return WeatherContext(location_id=location_id, weather=None, advisories=[], unavailable_reason=UNAVAILABLE_MESSAGE)
    return WeatherContext(location_id=location_id, weather=snapshot, advisories=_advisories_for(snapshot))


async def get_weather_context_async(location_id: str) -> WeatherContext:
    """POST-TEST BUG REPORT fix (issues #1/#2) — the async-safe entry point
    every route handler should call instead of get_weather_context directly.

    get_weather_context (and everything under it — urllib's blocking HTTP
    calls, the synchronous supabase-py client) is ordinary, blocking Python.
    Every route in this backend is declared `async def`, and uvicorn runs
    them all on one shared asyncio event loop; calling a blocking function
    directly from an async handler blocks that ENTIRE event loop for the
    call's full duration, stalling every other concurrent request on the
    server — not just this one. Weather is the one feature in this backend
    that makes real calls to a third-party network (Open-Meteo), so it's the
    one most likely to actually be slow or unreachable on a given network,
    and when it is, it was taking the whole app down with it (dashboard
    loads, animal/report creation, case actions — everything queues up
    behind the blocked event loop). Offloading the blocking work to the
    default executor thread pool (the same technique FastAPI's own
    `run_in_threadpool` uses under the hood, done directly here with the
    standard library so this module has no framework import of its own to
    keep in sync with whatever FastAPI version is installed) moves it off
    the event loop entirely; `wait_for` adds a hard ceiling so a lookup that
    somehow ignores its own internal timeout (e.g. a DNS stall) can never
    leave the caller — or the "Checking local weather..." UI — waiting
    forever. Still never raises, matching get_weather_context.
    """
    loop = asyncio.get_running_loop()
    try:
        return await asyncio.wait_for(
            loop.run_in_executor(None, functools.partial(get_weather_context, location_id)),
            timeout=WEATHER_ASYNC_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "Weather lookup for location %s exceeded %ss; returning unavailable rather than hanging",
            location_id,
            WEATHER_ASYNC_TIMEOUT_SECONDS,
        )
        return WeatherContext(location_id=location_id, weather=None, advisories=[], unavailable_reason=UNAVAILABLE_MESSAGE)
