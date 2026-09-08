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

LOCATION RESOLUTION, and why it used to fail outright:

Open-Meteo's geocoding API is a free-text search over a database of
POPULATED PLACES, not an address parser. Most small Indian villages simply
are not in it. In this project's own data that was not hypothetical: every
`locations` row had a null coordinate, and Gandamguda in Ranga Reddy -- the
village behind seven of the ten profiles -- had never once produced a
weather reading, because no tier of the geocoding ladder ever matched it.
Its farmers had only ever seen "Weather data is not available for this
location right now."

The ladder is therefore progressive AND it ends somewhere that cannot fail:

  1. the bare village name (a geocoder matches an indexed place best alone),
  2. the village qualified by district/state/country,
  3. the bare district name -- many Indian districts are named after their
     headquarters town, which IS indexed even when the district is not,
  4. district + state + country,
  5. state + country,
  6. the bundled published centroid for the state: offline, no network, from
     app/data/india_admin.json (see location_reference.state_centroid).

Tier 6 is the reliability floor. For any location whose state is one of
India's 36 states/UTs, coordinates always resolve, so weather is never
"unavailable" for a real Indian address. Nothing is fabricated at any tier
-- every coordinate is either a real geocoding result or a real published
centroid -- and each carries a PRECISION (EXACT / DISTRICT / STATE) that
travels all the way to the UI, so a reading fetched against a state
centroid is labelled a state-level approximation and never shown as the
village's own weather.

Whatever is resolved is WRITTEN BACK to the `locations` row (latitude,
longitude, coordinate_precision). That turns a five-call ladder into a
once-per-location cost, and it is also what gives the geospatial map real
points to plot.
"""
import asyncio
import functools
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Dict, List, NamedTuple, Optional, Tuple

from app.core.supabase_client import get_supabase_admin
from app.models.weather import (
    DailyEnvironment,
    EnvironmentalAdvisory,
    EnvironmentalConditionCount,
    EnvironmentalRiskTrend,
    EnvironmentalTrends,
    WeatherContext,
    WeatherHealthRisk,
    WeatherSnapshot,
)
from app.services import location_reference

logger = logging.getLogger(__name__)

WEATHER_CACHE_TTL_MINUTES = 60
REQUEST_TIMEOUT_SECONDS = 4

# The hard ceiling every async caller waits on (see
# get_weather_context_async below).
#
# This used to be 18s, sized for the worst case of 3 sequential geocode
# tiers plus a forecast call. That worst case now happens at most ONCE per
# location, because a resolved coordinate is written back to the
# `locations` row (see _persist_coordinates) instead of being thrown away —
# every subsequent lookup is a single forecast call. 18 seconds is far too
# long to leave a dashboard widget spinning for the common path, so the
# ceiling is now sized for it: one forecast call plus generous headroom.
# Exceeding it is not an error, it just yields the normal "weather
# unavailable" state, and the cached/stale-reading fallbacks still apply.
WEATHER_ASYNC_TIMEOUT_SECONDS = 6

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"

# Nominatim (OpenStreetMap's own geocoder) understands a STRUCTURED address
# -- village, county, state, postcode as separate fields -- which Open-Meteo's
# place-name search does not. That difference is the whole point: "Gandamguda,
# Ranga Reddy" is ambiguous and a name search silently picks one, whereas
# village + locality + PIN narrows to the actual place. Same OpenStreetMap
# data the map already renders, so the marker and the basemap agree.
#
# Nominatim's usage policy requires a descriptive User-Agent identifying the
# application, and asks for no more than one request per second. Both are
# honoured below. Volume is tiny in any case: a resolved coordinate is
# written back to the row, so a location is geocoded once, ever.
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_USER_AGENT = "SIH2026-LivestockHealthSurveillance/1.0 (livestock health surveillance; contact via project repository)"
_NOMINATIM_MIN_INTERVAL_SECONDS = 1.1

# Wall-clock ceiling on the whole geocoding ladder. Without it, a slow
# provider could eat the entire WEATHER_ASYNC_TIMEOUT_SECONDS budget and the
# request would be cut off BEFORE reaching the offline state-centroid
# fallback -- reintroducing the "weather unavailable" bug by way of a
# timeout. Once this is spent, the ladder stops calling the network and
# takes the offline tier, which always produces a coordinate.
_GEOCODE_BUDGET_SECONDS = 3.5
_GEOCODE_CALL_TIMEOUT_SECONDS = 2.5

# How many STRUCTURED lookups to spend on one location. Two, because the
# structured tiers are ordered most-specific-first: the first is the fullest
# address we have and the second is the best single fallback for it. Going
# further trades real latency (each one waits out the rate limit) for
# steadily worse answers, and the free-text ladder below covers the rest.
_MAX_STRUCTURED_ATTEMPTS = 2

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

# Thresholds for the weather-linked HEALTH RISK notes (see
# _health_risks_for). Separate constants from the care advisories above
# because they answer a different question: not "what should I do about the
# weather" but "what should I keep an eye on in my animals while it is like
# this". Set conservatively -- these fire on genuinely notable conditions,
# not on an ordinary warm afternoon, because a farmer who sees a warning
# every single day stops reading them.
COLD_STRESS_TEMP_C = 10.0
# Warm AND humid together is the combination that favours vector activity
# and skin/udder problems; either one alone is unremarkable.
VECTOR_ACTIVITY_TEMP_C = 28.0
VECTOR_ACTIVITY_HUMIDITY_PERCENT = 75.0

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


def _http_get_json(url: str, params: dict, headers: Optional[Dict[str, str]] = None, timeout: Optional[float] = None):
    """Best-effort GET-JSON. Returns None on ANY failure — bad network,
    timeout, non-200, or a response that isn't valid JSON — never raises.

    `headers` exists because Nominatim requires a descriptive User-Agent and
    returns 403 without one. `timeout` overrides the module default for the
    geocoding calls, which sit inside a wall-clock budget (see
    _GEOCODE_BUDGET_SECONDS) and must not be allowed to eat all of it.
    """
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(f"{url}?{query}", headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout or REQUEST_TIMEOUT_SECONDS) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError, OSError):
        logger.info("Geocoding/weather provider request failed: %s", url, exc_info=True)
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


# How precise a location's coordinate actually is. Stored on the row
# (`locations.coordinate_precision`) and carried through to the UI so a
# state-centroid coordinate is never presented as a village's own position.
PRECISION_EXACT = "EXACT"
PRECISION_DISTRICT = "DISTRICT"
PRECISION_STATE = "STATE"
_VALID_PRECISIONS = (PRECISION_EXACT, PRECISION_DISTRICT, PRECISION_STATE)


class ResolvedCoordinates(NamedTuple):
    latitude: float
    longitude: float
    precision: str


_last_nominatim_call = 0.0


def _nominatim_search(params: dict) -> Optional[Tuple[float, float]]:
    """One Nominatim lookup, rate-limited to their published policy.

    Returns the top result's coordinates, or None. Never raises: like every
    other network call in this module, a failure here degrades to the next
    tier rather than to an error.
    """
    global _last_nominatim_call
    elapsed = time.monotonic() - _last_nominatim_call
    if elapsed < _NOMINATIM_MIN_INTERVAL_SECONDS:
        time.sleep(_NOMINATIM_MIN_INTERVAL_SECONDS - elapsed)
    _last_nominatim_call = time.monotonic()

    data = _http_get_json(
        NOMINATIM_URL,
        {**params, "format": "json", "limit": 1, "countrycodes": "in", "addressdetails": 0},
        headers={"User-Agent": NOMINATIM_USER_AGENT, "Accept": "application/json"},
        timeout=_GEOCODE_CALL_TIMEOUT_SECONDS,
    )
    if not isinstance(data, list) or not data:
        return None
    try:
        return float(data[0]["lat"]), float(data[0]["lon"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _structured_address_queries(location_row: dict) -> List[Tuple[dict, str]]:
    """Nominatim STRUCTURED queries, most specific first.

    This is the tier that fixes "the plotted location is not the one I
    intended". A place-name search given "Gandamguda, Ranga Reddy" has
    several real candidates and picks one; a structured query carrying the
    locality and the PIN code narrows to the actual place. Ordering matters:
    each step drops the least reliable field rather than the most specific
    one, so the first hit is the most precise answer available.
    """
    village = (location_row.get("village") or "").strip()
    locality = (location_row.get("locality") or "").strip()
    block = (location_row.get("block") or "").strip()
    district = (location_row.get("district") or "").strip()
    state = (location_row.get("state") or "").strip()
    pincode = location_reference.normalize_pincode(location_row.get("pincode"))

    base = {"country": _COUNTRY_HINT}
    if state:
        base["state"] = state
    if district:
        base["county"] = district

    queries: List[Tuple[dict, str]] = []

    # 1. Everything we have. `street` is where Nominatim expects the most
    #    local descriptor, so the locality goes there and the village stays
    #    the settlement.
    if village and (locality or pincode):
        full = {**base, "city": village}
        if locality:
            full["street"] = locality
        if pincode:
            full["postalcode"] = pincode
        queries.append((full, PRECISION_EXACT))

    # 2. PIN + village, dropping the locality. A PIN code is a strong,
    #    unambiguous signal on its own and survives a misspelt locality.
    if village and pincode:
        queries.append(({**base, "city": village, "postalcode": pincode}, PRECISION_EXACT))

    # 3. Village within its block/mandal, for addresses with no PIN.
    if village and block:
        queries.append(({**base, "city": village, "street": block}, PRECISION_EXACT))

    # 4. Village within its district/state.
    if village:
        queries.append(({**base, "city": village}, PRECISION_EXACT))

    # 5. The PIN code alone still identifies a real delivery area — coarser
    #    than a village but far better than a district centroid.
    if pincode:
        queries.append(({**base, "postalcode": pincode}, PRECISION_EXACT))

    return queries


def _geocode_candidate_queries(location_row: dict) -> List[Tuple[str, str]]:
    """Open-Meteo free-text (query, precision) pairs, progressively broader.

    The fallback provider, tried after the structured tiers above. A
    blank/missing field is skipped rather than leaving a stray comma in the
    query text. The precision travels with the query because a hit on the
    district tier is a DISTRICT coordinate, not this village's own position,
    and the difference has to survive all the way to the map and the weather
    card.
    """
    village = (location_row.get("village") or "").strip()
    locality = (location_row.get("locality") or "").strip()
    district = (location_row.get("district") or "").strip()
    state = (location_row.get("state") or "").strip()

    queries: List[Tuple[str, str]] = []
    if locality and village:
        # The locality is often the name actually indexed for a settlement
        # that has grown into a city's outskirts, so try it qualified first.
        queries.append((", ".join(filter(None, [locality, district, state, _COUNTRY_HINT])), PRECISION_EXACT))
    if village:
        # The specific village, bare -- a place-name geocoder matches a real,
        # indexed name best on its own, without extra hierarchy text.
        queries.append((village, PRECISION_EXACT))
    if village and (district or state):
        # The same village, qualified by its wider administrative area, in
        # case the bare name was too ambiguous (matched the wrong place).
        queries.append((", ".join(filter(None, [village, district, state, _COUNTRY_HINT])), PRECISION_EXACT))
    if district and state:
        # The district as a named administrative area. Several Indian
        # districts are named after their headquarters town, so the bare
        # name resolves where the qualified string does not.
        queries.append((district, PRECISION_DISTRICT))
    if district or state:
        # Village dropped entirely -- most small/rural villages aren't in a
        # place-name database on their own, but their district usually is.
        queries.append((", ".join(filter(None, [district, state, _COUNTRY_HINT])), PRECISION_DISTRICT))
    if state:
        # The state alone, as a last network tier before the offline
        # fallback.
        queries.append((", ".join([state, _COUNTRY_HINT]), PRECISION_STATE))
    return queries


def _state_centroid_coordinates(location_row: dict) -> Optional[ResolvedCoordinates]:
    """The bundled, published centroid for this location's state.

    THE RELIABILITY FLOOR, and the reason weather stopped saying "not
    available for this location right now" for perfectly real addresses.
    Every tier above it depends on an external geocoder recognising a place
    name, and small Indian villages routinely are not indexed -- Gandamguda
    in Ranga Reddy had never once resolved, so that farmer had never seen
    weather at all.

    This tier needs no network and cannot fail for a location whose state is
    one of India's 36 states/UTs. The coordinate is a real published centroid
    from `app/data/india_admin.json` (see location_reference.state_centroid),
    never invented -- and it is labelled STATE, so nothing downstream can
    mistake it for the village's own position.
    """
    centroid = location_reference.state_centroid(location_row.get("state"))
    if centroid is None:
        return None
    return ResolvedCoordinates(centroid[0], centroid[1], PRECISION_STATE)


def _persist_coordinates(location_id: Optional[str], coords: ResolvedCoordinates) -> None:
    """Write freshly resolved coordinates back onto the `locations` row.

    PERFORMANCE: the ladder below costs up to five sequential external HTTP
    calls, and this module originally never stored what it resolved -- so
    every time the weather cache went stale (hourly) the same village was
    geocoded from scratch again, on the user's critical path. Coordinates for
    a fixed administrative place do not change, so this turns that ladder
    into a once-per-location cost. It is also what gives the geospatial map
    something to plot.

    Best-effort and non-fatal, like everything else in this module: if the
    write fails, the only consequence is that the next lookup resolves again.
    It only ever FILLS IN an empty column -- the update is conditional on
    latitude being null, so a coordinate someone entered deliberately is
    never overwritten by an approximate one.
    """
    if not location_id:
        return
    try:
        supabase = get_supabase_admin()
        supabase.table("locations").update(
            {
                "latitude": coords.latitude,
                "longitude": coords.longitude,
                "coordinate_precision": coords.precision,
            }
        ).eq("id", location_id).is_("latitude", "null").execute()
    except Exception:  # noqa: BLE001 - caching coordinates is never worth failing a request over
        logger.info("Could not persist resolved coordinates for location %s", location_id, exc_info=True)


def _resolve_coordinates(location_row: dict, location_id: Optional[str] = None) -> Optional[ResolvedCoordinates]:
    """Coordinates for a location, with how precise they are.

    Stored coordinates first; then the progressive geocoding ladder; then the
    offline state centroid, which cannot fail for a real Indian address. The
    result is written back so this only ever happens once per location.

    Returns None only when the row has no stored coordinate, nothing
    geocodes, AND the state is not one this project's reference data knows --
    i.e. genuinely not a resolvable Indian address (a demo/test row, or a
    typo no canonicalization could fix).
    """
    lat, lon = location_row.get("latitude"), location_row.get("longitude")
    if lat is not None and lon is not None:
        try:
            stored_precision = location_row.get("coordinate_precision")
            precision = stored_precision if stored_precision in _VALID_PRECISIONS else PRECISION_EXACT
            return ResolvedCoordinates(float(lat), float(lon), precision)
        except (TypeError, ValueError):
            pass

    deadline = time.monotonic() + _GEOCODE_BUDGET_SECONDS

    def _budget_left() -> bool:
        return time.monotonic() < deadline

    def _accept(point, precision: str) -> ResolvedCoordinates:
        resolved = ResolvedCoordinates(point[0], point[1], precision)
        _persist_coordinates(location_id or location_row.get("id"), resolved)
        return resolved

    # Structured first: this is what distinguishes one Gandamguda from
    # another. Only reached when the address actually carries something to
    # be specific with (see _structured_address_queries).
    for params, precision in _structured_address_queries(location_row)[:_MAX_STRUCTURED_ATTEMPTS]:
        if not _budget_left():
            break
        point = _nominatim_search(params)
        if point is not None:
            return _accept(point, precision)

    # Then the free-text provider, progressively broader.
    for query, precision in _geocode_candidate_queries(location_row):
        if not _budget_left():
            break
        point = _geocode(query)
        if point is not None:
            return _accept(point, precision)

    coords = _state_centroid_coordinates(location_row)
    if coords is not None:
        _persist_coordinates(location_id or location_row.get("id"), coords)
    return coords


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
    coords = _resolve_coordinates(location_row, location_id)
    if coords is None:
        return None
    current = _fetch_forecast(coords.latitude, coords.longitude)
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
        # This IS a live reading for this location -- but only as precise as
        # the coordinate it was fetched for. When the village itself could
        # not be geocoded and a district or state coordinate was used, say
        # so, exactly as the borrowed-reading tiers do (see _nearby_snapshot
        # and FarmerWeatherCard's "approximate" note). A reading fetched for
        # a state centroid must never be shown as this village's own weather.
        source=coords.precision,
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


def _health_risks_for(snapshot: WeatherSnapshot) -> List[WeatherHealthRisk]:
    """Livestock health risks that current conditions may favour.

    Rule-based and explainable, in exactly the same style as the triage and
    surveillance engines: plain numeric thresholds, each producing one
    hedged sentence plus the reading that triggered it.

    THREE THINGS THIS DELIBERATELY IS NOT:
      * It is not a diagnosis. Every message is phrased as possibility
        ("may increase the risk of", "monitor for"), never as a finding.
      * It is not fed by, and does not feed, the triage or surveillance
        engines. Weather never moves an animal's or a village's risk level.
      * It is not padded. When conditions are unremarkable this returns an
        empty list, and the UI says conditions look normal rather than
        inventing something to display.

    The associations below are general, widely-taught livestock husbandry
    (wet ground and foot problems; heat and reduced intake; warm humid air
    and biting insects) -- not a claim about any specific outbreak.
    """
    risks: List[WeatherHealthRisk] = []
    temperature = snapshot.temperature_c
    humidity = snapshot.humidity_percent
    rainfall = snapshot.rainfall_mm

    if rainfall is not None and rainfall >= HEAVY_RAINFALL_MM:
        risks.append(
            WeatherHealthRisk(
                code="WET_GROUND_FOOT_HEALTH",
                title="Wet ground conditions",
                message=(
                    "Prolonged wet, muddy standing areas may increase the risk of foot rot and "
                    "lameness. Monitor animals for limping or reluctance to walk, and try to keep "
                    "a dry area available for them to stand."
                ),
                because=f"About {rainfall:.1f} mm of recent rainfall.",
            )
        )
        risks.append(
            WeatherHealthRisk(
                code="STANDING_WATER_CONTAMINATION",
                title="Standing water",
                message=(
                    "Runoff and standing water can contaminate drinking sources, which may increase "
                    "the risk of digestive upsets and waterborne illness. Preventive attention to "
                    "clean drinking water may be useful."
                ),
                because=f"About {rainfall:.1f} mm of recent rainfall.",
            )
        )

    if temperature is not None and temperature >= HEAT_STRESS_TEMP_C:
        risks.append(
            WeatherHealthRisk(
                code="HEAT_STRESS",
                title="Heat stress",
                message=(
                    "Conditions may increase the risk of heat stress. Monitor livestock for rapid "
                    "breathing, drooling, or reduced feed intake, and make sure shade and water are "
                    "available through the hottest part of the day."
                ),
                because=f"Temperature around {temperature:.0f}°C.",
            )
        )

    if temperature is not None and temperature <= COLD_STRESS_TEMP_C:
        risks.append(
            WeatherHealthRisk(
                code="COLD_STRESS_RESPIRATORY",
                title="Cold conditions",
                message=(
                    "Cold and draughty housing may increase the risk of respiratory problems, "
                    "particularly in young or weak animals. Monitor for coughing or nasal "
                    "discharge and check bedding and wind protection."
                ),
                because=f"Temperature around {temperature:.0f}°C.",
            )
        )

    if (
        temperature is not None
        and humidity is not None
        and temperature >= VECTOR_ACTIVITY_TEMP_C
        and humidity >= VECTOR_ACTIVITY_HUMIDITY_PERCENT
    ):
        risks.append(
            WeatherHealthRisk(
                code="VECTOR_ACTIVITY",
                title="Warm, humid conditions",
                message=(
                    "Warm humid weather typically increases mosquito, tick and fly activity, which "
                    "may raise the risk of vector-borne disease. Monitor animals for unusual "
                    "clustering of bites, fever or listlessness, and consider your usual vector "
                    "control measures."
                ),
                because=f"Temperature around {temperature:.0f}°C with humidity around {humidity:.0f}%.",
            )
        )

    if humidity is not None and humidity >= HIGH_HUMIDITY_PERCENT:
        risks.append(
            WeatherHealthRisk(
                code="HUMID_SKIN_UDDER",
                title="Persistent damp",
                message=(
                    "Persistently damp bedding and coats may increase the risk of skin conditions "
                    "and udder infections. Preventive attention to dry bedding and clean, dry "
                    "udders before milking may be useful."
                ),
                because=f"Humidity around {humidity:.0f}%.",
            )
        )

    return risks


# ---------------------------------------------------------------------------
# Environmental TRENDS (official surveillance context)
#
# Everything above this line answers "what is the weather at one location
# right now" — the farmer's question. Everything below answers "what have
# environmental conditions been doing across a jurisdiction over the same
# window as the disease trends" — the official's question. Same stored
# observations, same risk thresholds, aggregated instead of instantaneous.
#
# Three rules keep this from becoming decorative or dishonest:
#
#   1. NO INVENTED DAYS. A day with no observation is omitted, never
#      emitted as zero. The report-count chart beside it zero-fills quite
#      correctly (a day with no reports had zero reports); a day with no
#      thermometer reading did not have a temperature of zero.
#   2. NO INVENTED TOTALS. Rainfall is reported as the largest single
#      reading that day, not a sum across observations that each already
#      describe "recent rainfall" for their own location.
#   3. COVERAGE IS REPORTED, NOT HIDDEN. Environmental history in this
#      system accumulates only as weather is actually looked up, so early
#      on it is genuinely thin. The counts travel with the data so the UI
#      can say so, rather than drawing a confident line through two points.
#
# And the standing rule from the rest of this module still holds: none of
# this feeds the triage or surveillance engines. Weather never moves an
# animal's triage level or a village's community risk. An outbreak signal
# has to come from reports.
# ---------------------------------------------------------------------------

NO_ENVIRONMENT_HISTORY_MESSAGE = (
    "No environmental readings have been recorded for this jurisdiction yet. "
    "Weather history builds up as locations are looked up."
)

# Cap on how many distinct sky conditions the condition mix reports. Beyond
# this the tail is noise ("Mostly clear" vs "Clear" vs "Fair") rather than
# signal for a surveillance reader.
ENVIRONMENT_CONDITION_LIMIT = 6


def _mean(values: List[float]) -> Optional[float]:
    if not values:
        return None
    return round(sum(values) / len(values), 1)


def _as_float(value) -> Optional[float]:
    """Supabase returns `numeric` columns as strings often enough that this
    has to be defensive. A value that will not parse is treated as absent —
    never as zero, which would silently drag every average down."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def summarize_environment_history(
    rows: List[dict],
    window_days: int,
    jurisdiction_location_count: Optional[int] = None,
) -> EnvironmentalTrends:
    """Turn raw `weather_observations` rows into official-facing trends.

    Deliberately PURE: it takes rows and returns a model, touching no
    database and no network, so the aggregation rules above are directly
    testable without any of the fetch/cache/fallback machinery around them.
    The caller (official_service.get_environmental_trends) owns fetching and
    jurisdiction scoping; this owns the arithmetic and the honesty rules.
    """
    by_date: Dict[str, Dict[str, list]] = {}
    condition_counts: Dict[str, int] = {}
    observed_locations = set()
    # code -> {title, message, dates:set, locations:set}
    risk_index: Dict[str, dict] = {}

    for row in rows:
        location_id = row.get("location_id")
        raw_observed_at = row.get("observed_at")
        if raw_observed_at is None:
            continue
        try:
            observed_at = _parse_timestamp(raw_observed_at)
        except (TypeError, ValueError):
            # A row we cannot place in time cannot contribute to a trend.
            continue

        date_key = observed_at.date().isoformat()
        bucket = by_date.setdefault(
            date_key, {"temperatures": [], "humidities": [], "rainfalls": [], "locations": set(), "count": 0}
        )
        bucket["count"] += 1
        if location_id:
            bucket["locations"].add(location_id)
            observed_locations.add(location_id)

        temperature = _as_float(row.get("temperature"))
        humidity = _as_float(row.get("humidity"))
        rainfall = _as_float(row.get("rainfall"))
        if temperature is not None:
            bucket["temperatures"].append(temperature)
        if humidity is not None:
            bucket["humidities"].append(humidity)
        if rainfall is not None:
            bucket["rainfalls"].append(rainfall)

        condition = row.get("weather_condition")
        if condition:
            condition_counts[condition] = condition_counts.get(condition, 0) + 1

        # Re-use the EXACT thresholds the farmer-facing advisory uses, rather
        # than a second copy that could drift away from it. One rule set,
        # two presentations.
        snapshot = WeatherSnapshot(
            location_id=location_id or "",
            temperature_c=temperature,
            humidity_percent=humidity,
            rainfall_mm=rainfall,
            weather_condition=condition,
            observed_at=observed_at,
        )
        for risk in _health_risks_for(snapshot):
            entry = risk_index.setdefault(
                risk.code,
                {"title": risk.title, "message": risk.message, "dates": set(), "locations": set()},
            )
            entry["dates"].add(date_key)
            if location_id:
                entry["locations"].add(location_id)

    daily = [
        DailyEnvironment(
            date=date_key,
            avg_temperature_c=_mean(bucket["temperatures"]),
            min_temperature_c=min(bucket["temperatures"]) if bucket["temperatures"] else None,
            max_temperature_c=max(bucket["temperatures"]) if bucket["temperatures"] else None,
            avg_humidity_percent=_mean(bucket["humidities"]),
            # Largest single reading, never a sum — see rule 2 above.
            max_rainfall_mm=max(bucket["rainfalls"]) if bucket["rainfalls"] else None,
            observation_count=bucket["count"],
            location_count=len(bucket["locations"]),
        )
        for date_key, bucket in sorted(by_date.items())
    ]

    condition_distribution = [
        EnvironmentalConditionCount(condition=condition, count=count)
        for condition, count in sorted(condition_counts.items(), key=lambda kv: (-kv[1], kv[0]))[
            :ENVIRONMENT_CONDITION_LIMIT
        ]
    ]

    # Most persistent first: days present, then how widely it was seen. A
    # condition that held for three weeks across four villages is the one an
    # official should read against their disease trend.
    risk_trends = [
        EnvironmentalRiskTrend(
            code=code,
            title=entry["title"],
            message=entry["message"],
            days_present=len(entry["dates"]),
            location_count=len(entry["locations"]),
            first_seen=min(entry["dates"]),
            last_seen=max(entry["dates"]),
        )
        for code, entry in risk_index.items()
    ]
    risk_trends.sort(key=lambda r: (-r.days_present, -r.location_count, r.code))

    return EnvironmentalTrends(
        window_days=window_days,
        daily=daily,
        condition_distribution=condition_distribution,
        risk_trends=risk_trends,
        observation_count=sum(b["count"] for b in by_date.values()),
        observed_location_count=len(observed_locations),
        jurisdiction_location_count=jurisdiction_location_count,
        unavailable_reason=None if by_date else NO_ENVIRONMENT_HISTORY_MESSAGE,
    )


def get_weather_context(location_id: str) -> WeatherContext:
    """Top-level entry point used by both new endpoints. Never raises."""
    try:
        snapshot = _get_or_fetch_snapshot(location_id)
    except Exception:  # noqa: BLE001 - absolute last resort; this function must never raise
        logger.warning("Unexpected error resolving weather for location %s", location_id, exc_info=True)
        snapshot = None

    if snapshot is None:
        return WeatherContext(location_id=location_id, weather=None, advisories=[], unavailable_reason=UNAVAILABLE_MESSAGE)
    return WeatherContext(
        location_id=location_id,
        weather=snapshot,
        advisories=_advisories_for(snapshot),
        health_risks=_health_risks_for(snapshot),
    )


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
